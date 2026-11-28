package pipeline

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/mmdemirbas/mutercim/internal/config"
	"github.com/mmdemirbas/mutercim/internal/model"
	"github.com/mmdemirbas/mutercim/internal/reader"
	"github.com/mmdemirbas/mutercim/internal/workspace"
)

type mockProvider struct {
	response string
}

func (m *mockProvider) Name() string         { return "mock" }
func (m *mockProvider) SupportsVision() bool { return true }
func (m *mockProvider) ReadFromImage(ctx context.Context, image []byte, systemPrompt, userPrompt string) (string, error) {
	return m.response, nil
}
func (m *mockProvider) Translate(ctx context.Context, systemPrompt, userPrompt string) (string, error) {
	return m.response, nil
}

// setupReadWorkspace creates a workspace with images already in cut/<stem>/.
func setupReadWorkspace(t *testing.T, stem string, pageFiles ...string) (*workspace.Workspace, *config.Config) {
	t.Helper()
	dir := t.TempDir()

	imagesDir := filepath.Join(dir, "cut", stem)
	if err := os.MkdirAll(imagesDir, 0750); err != nil {
		t.Fatalf("mkdir images: %v", err)
	}

	for _, pf := range pageFiles {
		if err := os.WriteFile(filepath.Join(imagesDir, pf), []byte("fake-image"), 0600); err != nil {
			t.Fatalf("write image %s: %v", pf, err)
		}
	}

	// Create a minimal config file so mtime checks can reference it
	if err := os.WriteFile(filepath.Join(dir, "mutercim.yaml"), []byte("book:\n  title: test\n"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.MkdirAll(filepath.Join(dir, "knowledge"), 0750); err != nil {
		t.Fatal(err)
	}

	ws := &workspace.Workspace{Root: dir}
	cfg := &config.Config{
		Inputs: []config.InputSpec{{Path: "./input/" + stem + ".pdf"}},
		Cut:    config.CutConfig{DPI: 300},
		Read: config.ReadConfig{
			Models:      []config.ModelSpec{{Provider: "mock", Model: "test-model"}},
			Concurrency: 1,
			Retry:       config.RetryConfig{MaxAttempts: 1, BackoffSeconds: 1},
		},
	}

	return ws, cfg
}

func TestReadPipeline(t *testing.T) {
	ws, cfg := setupReadWorkspace(t, "testinput", "001.png")

	// Provider returns region-based response (new format)
	response := `{
		"regions": [
			{"id": "r1", "bbox": [400, 50, 700, 60], "text": "باب الألف", "type": "header"},
			{"id": "r2", "bbox": [800, 150, 600, 400], "text": "test hadith", "type": "entry"}
		],
		"reading_order": ["r1", "r2"],
		"warnings": []
	}`

	result, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &mockProvider{response: response},
	})
	if err != nil {
		t.Fatalf("Read() error: %v", err)
	}

	// Verify output file was created with v2.0 format
	outputPath := filepath.Join(ws.ReadDir(), "testinput", "001.json")
	data, err := os.ReadFile(outputPath) //nolint:gosec // G304: path is internal workspace path, not user input
	if err != nil {
		t.Fatalf("read output: %v", err)
	}

	var page model.RegionPage
	if err := json.Unmarshal(data, &page); err != nil {
		t.Fatalf("unmarshal output: %v", err)
	}
	if page.Version != "2.0" {
		t.Errorf("expected version 2.0, got %q", page.Version)
	}
	if page.PageNumber != 1 {
		t.Errorf("expected page number 1, got %d", page.PageNumber)
	}
	if len(page.Regions) != 2 {
		t.Errorf("expected 2 regions, got %d", len(page.Regions))
	}

	// Verify PhaseResult counts
	if result.Completed != 1 {
		t.Errorf("expected result.Completed=1, got %d", result.Completed)
	}
}

// backdate moves the modification time of each path into the past.
func backdate(t *testing.T, paths ...string) {
	t.Helper()
	past := time.Now().Add(-10 * time.Second)
	for _, path := range paths {
		if err := os.Chtimes(path, past, past); err != nil {
			t.Fatal(err)
		}
	}
}

func TestReadPipelineSkipsCompleted(t *testing.T) {
	ws, cfg := setupReadWorkspace(t, "testinput", "001.png")

	// Set all inputs to the past so output appears newer
	if err := os.MkdirAll(ws.KnowledgeDir(), 0750); err != nil {
		t.Fatal(err)
	}
	backdate(t, filepath.Join(ws.CutDir(), "testinput", "001.png"), ws.KnowledgeDir(), ws.ConfigPath())

	// Create the output file so skip logic sees it as up-to-date
	outputDir := filepath.Join(ws.ReadDir(), "testinput")
	if err := os.MkdirAll(outputDir, 0750); err != nil {
		t.Fatal(err)
	}
	outputPath := filepath.Join(outputDir, "001.json")
	if err := os.WriteFile(outputPath, []byte(`{"version":"1.0","page_number":1}`), 0600); err != nil {
		t.Fatal(err)
	}

	result, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &mockProvider{response: `{"regions":[],"reading_order":[],"warnings":[]}`},
	})
	if err != nil {
		t.Fatalf("Read() error: %v", err)
	}

	if result.Skipped != 1 {
		t.Errorf("Skipped = %d, want 1", result.Skipped)
	}
	if result.Completed != 0 {
		t.Errorf("Completed = %d, want 0", result.Completed)
	}

	// Output should still contain original content (not re-processed)
	data, err := os.ReadFile(outputPath) //nolint:gosec // G304: path is internal workspace path, not user input
	if err != nil {
		t.Fatalf("read output: %v", err)
	}
	if string(data) != `{"version":"1.0","page_number":1}` {
		t.Error("output was overwritten — page should have been skipped")
	}
}

func TestReadPipelineNoImages(t *testing.T) {
	dir := t.TempDir()

	// cut/ exists but is empty (no subdirs)
	if err := os.MkdirAll(filepath.Join(dir, "cut"), 0750); err != nil {
		t.Fatal(err)
	}

	ws := &workspace.Workspace{Root: dir}
	cfg := &config.Config{}

	_, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &mockProvider{response: "{}"},
	})
	if err == nil {
		t.Fatal("expected error when no images found")
	}
	if got := err.Error(); got != "no page images found in "+ws.CutDir()+" — run 'mutercim cut' first" {
		t.Errorf("unexpected error: %q", got)
	}
}

func TestReadPipelineMissingImagesDir(t *testing.T) {
	dir := t.TempDir()

	// cut/ doesn't exist at all
	ws := &workspace.Workspace{Root: dir}
	cfg := &config.Config{}

	_, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &mockProvider{response: "{}"},
	})
	if err == nil {
		t.Fatal("expected error when images dir missing")
	}
}

func TestReadPipelinePerInputPages(t *testing.T) {
	ws, cfg := setupReadWorkspace(t, "testinput", "001.png", "002.png")
	// Per-input pages: only process page 1
	cfg.Inputs = []config.InputSpec{{Path: "./input/testinput.pdf", Pages: "1"}}

	response := `{"regions": [], "reading_order": [], "warnings": []}`

	_, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &mockProvider{response: response},
	})
	if err != nil {
		t.Fatalf("Read() error: %v", err)
	}

	page1 := filepath.Join(ws.ReadDir(), "testinput", "001.json")
	if _, err := os.Stat(page1); err != nil {
		t.Errorf("expected page 1 output, got error: %v", err)
	}

	page2 := filepath.Join(ws.ReadDir(), "testinput", "002.json")
	if _, err := os.Stat(page2); err == nil {
		t.Error("page 2 should not be processed when per-input pages is '1'")
	}
}

func TestReadPipelineCLIPagesOverridePerInput(t *testing.T) {
	ws, cfg := setupReadWorkspace(t, "testinput", "001.png", "002.png")
	cfg.Inputs = []config.InputSpec{{Path: "./input/testinput.pdf", Pages: "1"}}

	response := `{"regions": [], "reading_order": [], "warnings": []}`

	// CLI override: process page 2 only
	_, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &mockProvider{response: response},
		Pages:     []int{2},
	})
	if err != nil {
		t.Fatalf("Read() error: %v", err)
	}

	page1 := filepath.Join(ws.ReadDir(), "testinput", "001.json")
	if _, err := os.Stat(page1); err == nil {
		t.Error("page 1 should not be processed when CLI pages override is [2]")
	}

	page2 := filepath.Join(ws.ReadDir(), "testinput", "002.json")
	if _, err := os.Stat(page2); err != nil {
		t.Errorf("expected page 2 output, got error: %v", err)
	}
}

func TestReadPipelineMultiInput(t *testing.T) {
	dir := t.TempDir()

	// Create image directories for two stems
	for _, stem := range []string{"stem1", "stem2"} {
		imagesDir := filepath.Join(dir, "cut", stem)
		if err := os.MkdirAll(imagesDir, 0750); err != nil {
			t.Fatalf("mkdir images for %s: %v", stem, err)
		}
		if err := os.WriteFile(filepath.Join(imagesDir, "001.png"), []byte("fake-image"), 0600); err != nil {
			t.Fatalf("write image for %s: %v", stem, err)
		}
	}

	ws := &workspace.Workspace{Root: dir}
	cfg := &config.Config{
		Inputs: []config.InputSpec{
			{Path: "./input/stem1.pdf"},
			{Path: "./input/stem2.pdf"},
		},
		Cut: config.CutConfig{DPI: 300},
		Read: config.ReadConfig{
			Models:      []config.ModelSpec{{Provider: "mock", Model: "test-model"}},
			Concurrency: 1,
			Retry:       config.RetryConfig{MaxAttempts: 1, BackoffSeconds: 1},
		},
	}

	response := `{
		"regions": [
			{"id": "r1", "bbox": [0, 0, 100, 50], "text": "test", "type": "entry"}
		],
		"reading_order": ["r1"],
		"warnings": []
	}`

	_, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &mockProvider{response: response},
	})
	if err != nil {
		t.Fatalf("Read() error: %v", err)
	}

	// Verify output files exist with v2.0 format for both stems
	for _, stem := range []string{"stem1", "stem2"} {
		outputPath := filepath.Join(ws.ReadDir(), stem, "001.json")
		data, err := os.ReadFile(outputPath) //nolint:gosec // G304: path is internal workspace path
		if err != nil {
			t.Fatalf("read output for %s: %v", stem, err)
		}

		var page model.RegionPage
		if err := json.Unmarshal(data, &page); err != nil {
			t.Fatalf("unmarshal output for %s: %v", stem, err)
		}
		if page.PageNumber != 1 {
			t.Errorf("%s: expected page number 1, got %d", stem, page.PageNumber)
		}
		if page.Version != "2.0" {
			t.Errorf("%s: expected version 2.0, got %q", stem, page.Version)
		}
	}
}

type failingProvider struct{}

func (m *failingProvider) Name() string         { return "failing" }
func (m *failingProvider) SupportsVision() bool { return true }
func (m *failingProvider) ReadFromImage(ctx context.Context, image []byte, systemPrompt, userPrompt string) (string, error) {
	return "", fmt.Errorf("mock API failure")
}
func (m *failingProvider) Translate(ctx context.Context, systemPrompt, userPrompt string) (string, error) {
	return "", fmt.Errorf("mock API failure")
}

func TestReadPipeline_AllPagesFail_ReturnsZeroCompleted(t *testing.T) {
	ws, cfg := setupReadWorkspace(t, "testinput", "001.png", "002.png")

	// Provider that always fails
	result, err := Read(context.Background(), ReadOptions{
		Workspace: ws,
		Config:    cfg,
		Provider:  &failingProvider{},
	})
	if err != nil {
		t.Fatalf("Read() should not return error (individual pages fail gracefully), got: %v", err)
	}
	if result.Completed != 0 {
		t.Errorf("expected 0 completed, got %d", result.Completed)
	}
	if result.Failed != 2 {
		t.Errorf("expected 2 failed, got %d", result.Failed)
	}
}

func TestSaveRegionPage(t *testing.T) {
	dir := t.TempDir()

	page := &model.RegionPage{
		Version:    "2.0",
		PageNumber: 5,
		PageSize:   model.PageSize{Width: 1500, Height: 2200},
		Regions: []model.Region{
			{ID: "r1", BBox: model.BBox{0, 0, 100, 50}, Text: "test", Type: model.RegionTypeEntry},
		},
		ReadingOrder: []string{"r1"},
	}

	if err := saveRegionPage(dir, 5, 100, page); err != nil {
		t.Fatalf("saveRegionPage() error: %v", err)
	}

	path := filepath.Join(dir, "005.json")
	data, err := os.ReadFile(path) //nolint:gosec // G304: path is from t.TempDir(), not user input
	if err != nil {
		t.Fatalf("read output: %v", err)
	}

	var loaded model.RegionPage
	if err := json.Unmarshal(data, &loaded); err != nil {
		t.Fatalf("unmarshal: %v", err)
	}
	if loaded.PageNumber != 5 {
		t.Errorf("expected page 5, got %d", loaded.PageNumber)
	}
	if loaded.Version != "2.0" {
		t.Errorf("expected version 2.0, got %q", loaded.Version)
	}
	if len(loaded.Regions) != 1 {
		t.Errorf("expected 1 region, got %d", len(loaded.Regions))
	}

	// Verify no .tmp file left behind
	tmpPath := path + ".tmp"
	if _, err := os.Stat(tmpPath); err == nil {
		t.Error("tmp file should not exist after successful save")
	}
}

func TestCountRegionTypes(t *testing.T) {
	regions := []model.Region{
		{Type: model.RegionTypeEntry},
		{Type: model.RegionTypeEntry},
		{Type: model.RegionTypeHeader},
		{Type: model.RegionTypeFootnote},
		{Type: model.RegionTypeSeparator},
		{Type: model.RegionTypeFootnote},
		{Type: model.RegionTypeEntry},
	}

	entries := countRegionType(regions, model.RegionTypeEntry)
	footnotes := countRegionType(regions, model.RegionTypeFootnote)
	if entries != 3 {
		t.Errorf("entries = %d, want 3", entries)
	}
	if footnotes != 2 {
		t.Errorf("footnotes = %d, want 2", footnotes)
	}

	// Empty list
	e := countRegionType(nil, model.RegionTypeEntry)
	f := countRegionType(nil, model.RegionTypeFootnote)
	if e != 0 || f != 0 {
		t.Errorf("empty: entries=%d, footnotes=%d, want 0,0", e, f)
	}
}

func TestBuildOCRRegions(t *testing.T) {
	layout := []model.Region{
		{ID: "r1", BBox: model.BBox{10, 20, 100, 50}, Type: "entry"},
		{ID: "r2", BBox: model.BBox{10, 60, 100, 80}, Type: "footnote"},
	}

	tests := []struct {
		name       string
		ocrRegions []model.OCRRegion
		layout     []model.Region
		want       []reader.OCRRegionData
	}{
		{
			name:       "empty ocr regions",
			ocrRegions: nil,
			layout:     layout,
			want:       []reader.OCRRegionData{},
		},
		{
			name:       "matching regions populate bbox and type",
			ocrRegions: []model.OCRRegion{{ID: "r1", Text: "entry text"}, {ID: "r2", Text: "footnote text"}},
			layout:     layout,
			want: []reader.OCRRegionData{
				{ID: "r1", Text: "entry text", BBox: model.BBox{10, 20, 100, 50}, Type: "entry"},
				{ID: "r2", Text: "footnote text", BBox: model.BBox{10, 60, 100, 80}, Type: "footnote"},
			},
		},
		{
			name:       "unmatched ocr region gets zero bbox and empty type",
			ocrRegions: []model.OCRRegion{{ID: "r99", Text: "orphan"}},
			layout:     layout,
			want:       []reader.OCRRegionData{{ID: "r99", Text: "orphan", BBox: model.BBox{}, Type: ""}},
		},
		{
			name:       "no layout regions produces empty bbox and type for all",
			ocrRegions: []model.OCRRegion{{ID: "r1", Text: "text"}},
			layout:     nil,
			want:       []reader.OCRRegionData{{ID: "r1", Text: "text", BBox: model.BBox{}, Type: ""}},
		},
	}

	for _, tc := range tests {
		t.Run(tc.name, func(t *testing.T) {
			got := buildOCRRegions(tc.ocrRegions, tc.layout)
			if len(got) != len(tc.want) {
				t.Fatalf("len = %d, want %d", len(got), len(tc.want))
			}
			for i, g := range got {
				w := tc.want[i]
				if g.ID != w.ID || g.Text != w.Text || g.BBox != w.BBox || g.Type != w.Type {
					t.Errorf("[%d] got %+v, want %+v", i, g, w)
				}
			}
		})
	}
}
