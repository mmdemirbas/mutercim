package ocr

import (
	"context"
	"os"
	"testing"
)

// mockTool implements Tool for testing.
type mockTool struct {
	name       string
	started    bool
	stopped    bool
	ready      bool
	regionsFn  func(ctx context.Context, imagePath string, regions []RegionInput) (*Result, error)
	fullPageFn func(ctx context.Context, imagePath string) (*Result, error)
}

func (m *mockTool) Name() string                   { return m.name }
func (m *mockTool) Start(_ context.Context) error  { m.started = true; return nil }
func (m *mockTool) Stop(_ context.Context) error   { m.stopped = true; return nil }
func (m *mockTool) IsReady(_ context.Context) bool { return m.ready }
func (m *mockTool) RecognizeRegions(ctx context.Context, imagePath string, regions []RegionInput) (*Result, error) {
	if m.regionsFn != nil {
		return m.regionsFn(ctx, imagePath, regions)
	}
	return &Result{}, nil
}
func (m *mockTool) RecognizeFullPage(ctx context.Context, imagePath string) (*Result, error) {
	if m.fullPageFn != nil {
		return m.fullPageFn(ctx, imagePath)
	}
	return &Result{}, nil
}

func TestNewTool_paddleocr_vl(t *testing.T) {
	tool := NewTool("paddleocr-vl")
	if _, ok := tool.(*PaddleOCRVLTool); !ok {
		t.Fatalf("NewTool(paddleocr-vl) = %T, want *PaddleOCRVLTool", tool)
	}
	if tool.Name() != "paddleocr-vl" {
		t.Errorf("Name() = %q, want paddleocr-vl", tool.Name())
	}
}

func TestNewTool_removed_qari_is_unknown(t *testing.T) {
	if tool := NewTool("qari"); tool != nil {
		t.Errorf("NewTool(qari) = %T, want nil", tool)
	}
}

func TestNewTool_empty(t *testing.T) {
	tool := NewTool("")
	if tool != nil {
		t.Errorf("NewTool('') should return nil, got %v", tool)
	}
}

func TestNewTool_unknown(t *testing.T) {
	tool := NewTool("unknown")
	if tool != nil {
		t.Errorf("NewTool(unknown) should return nil, got %v", tool)
	}
}

func TestNoopTool(t *testing.T) {
	noop := &NoopTool{}
	ctx := context.Background()

	if noop.Name() != "" {
		t.Errorf("NoopTool.Name() = %q, want empty", noop.Name())
	}
	if err := noop.Start(ctx); err != nil {
		t.Errorf("NoopTool.Start() error: %v", err)
	}
	if err := noop.Stop(ctx); err != nil {
		t.Errorf("NoopTool.Stop() error: %v", err)
	}
	if noop.IsReady(ctx) {
		t.Error("NoopTool.IsReady() should return false")
	}

	_, err := noop.RecognizeRegions(ctx, "test.png", nil)
	if err != ErrDisabled {
		t.Errorf("NoopTool.RecognizeRegions() error = %v, want ErrDisabled", err)
	}

	_, err = noop.RecognizeFullPage(ctx, "test.png")
	if err != ErrDisabled {
		t.Errorf("NoopTool.RecognizeFullPage() error = %v, want ErrDisabled", err)
	}
}

func TestMockTool_interface(t *testing.T) {
	// Ensure mockTool implements Tool interface
	var _ Tool = &mockTool{}
}

func TestRegionInput(t *testing.T) {
	r := RegionInput{
		ID:   "r1",
		BBox: [4]int{10, 20, 100, 200},
	}
	if r.ID != "r1" {
		t.Errorf("ID = %q, want r1", r.ID)
	}
	if r.BBox[0] != 10 || r.BBox[1] != 20 || r.BBox[2] != 100 || r.BBox[3] != 200 {
		t.Errorf("BBox = %v, want [10,20,100,200]", r.BBox)
	}
}

func TestResult_regions(t *testing.T) {
	r := &Result{
		Regions: []RegionResult{
			{ID: "r1", Text: "hello", ElapsedMs: 100},
			{ID: "r2", Text: "world", ElapsedMs: 200},
		},
		Model:   "test-model",
		TotalMs: 300,
	}
	if len(r.Regions) != 2 {
		t.Fatalf("Regions len = %d, want 2", len(r.Regions))
	}
	if r.Regions[0].Text != "hello" {
		t.Errorf("Regions[0].Text = %q, want hello", r.Regions[0].Text)
	}
	if r.Model != "test-model" {
		t.Errorf("Model = %q, want test-model", r.Model)
	}
}

func TestResult_fullText(t *testing.T) {
	r := &Result{
		FullText: "full page text",
		Model:    "test-model",
		TotalMs:  500,
	}
	if r.FullText != "full page text" {
		t.Errorf("FullText = %q, want 'full page text'", r.FullText)
	}
	if len(r.Regions) != 0 {
		t.Errorf("Regions should be empty for full text, got %d", len(r.Regions))
	}
}

// createTestImage creates a minimal PNG file for testing.
func createTestImage(path string) error {
	// Minimal valid PNG: 1x1 pixel white image
	data := []byte{
		0x89, 0x50, 0x4E, 0x47, 0x0D, 0x0A, 0x1A, 0x0A, // PNG signature
		0x00, 0x00, 0x00, 0x0D, 0x49, 0x48, 0x44, 0x52, // IHDR chunk
		0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00, 0x01,
		0x08, 0x02, 0x00, 0x00, 0x00, 0x90, 0x77, 0x53,
		0xDE, 0x00, 0x00, 0x00, 0x0C, 0x49, 0x44, 0x41, // IDAT chunk
		0x54, 0x08, 0xD7, 0x63, 0xF8, 0xCF, 0xC0, 0x00,
		0x00, 0x00, 0x02, 0x00, 0x01, 0xE2, 0x21, 0xBC,
		0x33, 0x00, 0x00, 0x00, 0x00, 0x49, 0x45, 0x4E, // IEND chunk
		0x44, 0xAE, 0x42, 0x60, 0x82,
	}
	return os.WriteFile(path, data, 0600)
}
