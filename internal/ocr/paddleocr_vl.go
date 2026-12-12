package ocr

import (
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"log/slog"
	"mime/multipart"
	"net/http"
	"os"
	"time"

	"github.com/mmdemirbas/mutercim/internal/pyhelper"
)

// ToolPaddleOCRVL is the ocr.tool name of PaddleOCR-VL-1.8.
const ToolPaddleOCRVL = "paddleocr-vl"

const (
	// paddleProject is the python-tools/<name>/ directory of the server.
	paddleProject = "paddleocr-vl"

	// paddleStartTimeout covers loading the 0.9B model in float32 from the
	// Hugging Face cache. The first run downloads it (3.6 GB in the cache) before
	// that; uv sync, which may download torch, runs before the clock starts.
	paddleStartTimeout = 10 * time.Minute

	// paddleRequestTimeout bounds one request. A page's regions are read in
	// one request, one after another; the slowest race page took 11 minutes
	// on an M-series Mac, so this leaves room for a slower machine.
	paddleRequestTimeout = 90 * time.Minute
)

// errNotStarted is returned by the read methods before Start.
var errNotStarted = errors.New("paddleocr-vl not started")

// PaddleOCRVLTool reads page regions with PaddleOCR-VL-1.8 (0.9B), run
// natively on the host through uv: python-tools/paddleocr-vl/server.py,
// on MPS on Apple silicon (Docker on a Mac has no GPU). The model and its
// settings are the ones the December 2026 reading race measured; see
// eval/altin/RESULTS-2026-12.md. Its raw text goes through PostProcess in
// the ocr stage.
type PaddleOCRVLTool struct {
	port   int // the server's loopback port; zero until Start
	client *http.Client
	server *pyhelper.Server
}

// NewPaddleOCRVLTool returns a PaddleOCR-VL tool that is not started yet.
func NewPaddleOCRVLTool() *PaddleOCRVLTool {
	return &PaddleOCRVLTool{client: &http.Client{Timeout: paddleRequestTimeout}}
}

// Name returns "paddleocr-vl".
func (p *PaddleOCRVLTool) Name() string { return ToolPaddleOCRVL }

// Start syncs the uv project, launches the server on a free loopback port
// and waits until the model has loaded. A second Start is a no-op.
func (p *PaddleOCRVLTool) Start(ctx context.Context) error {
	if p.server != nil {
		return nil
	}
	dir := pyhelper.FindProjectDir(paddleProject)
	if dir == "" {
		return fmt.Errorf("python-tools/%s not found; run mutercim from its repository or keep python-tools/ beside the binary", paddleProject)
	}
	srv := &pyhelper.Server{
		ProjectDir:   dir,
		Script:       "server.py",
		StartTimeout: paddleStartTimeout,
		Logger:       slog.Default(),
	}
	if err := srv.Start(ctx); err != nil {
		return fmt.Errorf("start paddleocr-vl: %w", err)
	}
	p.server = srv
	p.port = srv.Port()
	slog.Info("paddleocr-vl ready", "port", p.port, "project", dir)
	return nil
}

// Stop terminates the server and its model. Safe to call when not started
// and more than once.
func (p *PaddleOCRVLTool) Stop(ctx context.Context) error {
	if p.server == nil {
		return nil
	}
	err := p.server.Stop(ctx)
	p.server = nil
	p.port = 0
	return err
}

// IsReady reports whether the server answers /health with "ready".
func (p *PaddleOCRVLTool) IsReady(ctx context.Context) bool {
	if p.port == 0 {
		return false
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, p.url("/health"), nil)
	if err != nil {
		return false
	}
	resp, err := p.client.Do(req)
	if err != nil {
		return false
	}
	defer closeBody(resp, "/health")
	var health struct {
		Status string `json:"status"`
	}
	if resp.StatusCode != http.StatusOK || json.NewDecoder(resp.Body).Decode(&health) != nil {
		return false
	}
	return health.Status == "ready"
}

// regionsResponse is the JSON answer of POST /ocr/regions.
type regionsResponse struct {
	Results []struct {
		ID          string `json:"id"`
		Text        string `json:"text"`
		ElapsedMs   int    `json:"elapsed_ms"`
		HitTokenCap bool   `json:"hit_token_cap"`
	} `json:"results"`
	Model        string `json:"model"`
	TotalElapsed int    `json:"total_elapsed_ms"`
}

// pageResponse is the JSON answer of POST /ocr.
type pageResponse struct {
	Text        string `json:"text"`
	Model       string `json:"model"`
	ElapsedMs   int    `json:"elapsed_ms"`
	HitTokenCap bool   `json:"hit_token_cap"`
}

// RecognizeRegions reads each region of the page image on its own; the
// server crops each one at its exact box.
func (p *PaddleOCRVLTool) RecognizeRegions(ctx context.Context, imagePath string, regions []RegionInput) (*Result, error) {
	type regionReq struct {
		ID   string `json:"id"`
		BBox [4]int `json:"bbox"`
	}
	reqs := make([]regionReq, len(regions))
	for i, r := range regions {
		reqs[i] = regionReq(r)
	}
	regionsJSON, err := json.Marshal(reqs)
	if err != nil {
		return nil, fmt.Errorf("marshal regions: %w", err)
	}
	body, err := p.post(ctx, "/ocr/regions", imagePath, string(regionsJSON))
	if err != nil {
		return nil, err
	}
	var resp regionsResponse
	if err := json.Unmarshal(body, &resp); err != nil {
		return nil, fmt.Errorf("decode paddleocr-vl /ocr/regions response: %w", err)
	}
	results := make([]RegionResult, len(resp.Results))
	for i, r := range resp.Results {
		results[i] = RegionResult{ID: r.ID, Text: r.Text, ElapsedMs: r.ElapsedMs, HitTokenCap: r.HitTokenCap}
	}
	return &Result{Regions: results, Model: resp.Model, TotalMs: resp.TotalElapsed}, nil
}

// RecognizeFullPage reads the whole page image as one region.
func (p *PaddleOCRVLTool) RecognizeFullPage(ctx context.Context, imagePath string) (*Result, error) {
	body, err := p.post(ctx, "/ocr", imagePath, "")
	if err != nil {
		return nil, err
	}
	var resp pageResponse
	if err := json.Unmarshal(body, &resp); err != nil {
		return nil, fmt.Errorf("decode paddleocr-vl /ocr response: %w", err)
	}
	return &Result{FullText: resp.Text, FullTextHitTokenCap: resp.HitTokenCap,
		Model: resp.Model, TotalMs: resp.ElapsedMs}, nil
}

func (p *PaddleOCRVLTool) url(path string) string {
	return fmt.Sprintf("http://127.0.0.1:%d%s", p.port, path)
}

// post sends imagePath (and regionsJSON, when not empty) as multipart form
// data to path and returns the body of a 200 answer.
func (p *PaddleOCRVLTool) post(ctx context.Context, path, imagePath, regionsJSON string) ([]byte, error) {
	if p.port == 0 {
		return nil, errNotStarted
	}
	form := &bytes.Buffer{}
	writer := multipart.NewWriter(form)
	if err := addFileField(writer, "image", imagePath); err != nil {
		return nil, fmt.Errorf("add image to request: %w", err)
	}
	if regionsJSON != "" {
		if err := writer.WriteField("regions", regionsJSON); err != nil {
			return nil, fmt.Errorf("add regions field: %w", err)
		}
	}
	if err := writer.Close(); err != nil {
		return nil, fmt.Errorf("close multipart writer: %w", err)
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, p.url(path), form)
	if err != nil {
		return nil, fmt.Errorf("create request: %w", err)
	}
	req.Header.Set("Content-Type", writer.FormDataContentType())
	resp, err := p.client.Do(req)
	if err != nil {
		return nil, fmt.Errorf("paddleocr-vl %s: %w", path, err)
	}
	defer closeBody(resp, path)
	body, err := io.ReadAll(resp.Body)
	if err != nil {
		return nil, fmt.Errorf("read paddleocr-vl %s response: %w", path, err)
	}
	if resp.StatusCode != http.StatusOK {
		return nil, fmt.Errorf("paddleocr-vl %s failed (status %d): %s", path, resp.StatusCode, truncateStr(string(body), 500))
	}
	return body, nil
}

func closeBody(resp *http.Response, what string) {
	if err := resp.Body.Close(); err != nil {
		slog.Warn("paddleocr-vl: close response body", "request", what, "error", err)
	}
}

// addFileField adds a file to a multipart writer.
func addFileField(writer *multipart.Writer, fieldName, filePath string) error {
	f, err := os.Open(filePath) //nolint:gosec // G304: filePath is an internal image path, not user-controlled HTTP input
	if err != nil {
		return err
	}
	defer func() {
		if err := f.Close(); err != nil {
			slog.Warn("close image file", "path", filePath, "error", err)
		}
	}()
	part, err := writer.CreateFormFile(fieldName, f.Name())
	if err != nil {
		return err
	}
	_, err = io.Copy(part, f)
	return err
}

// truncateStr truncates a string for logging, appending "..." if truncated.
func truncateStr(s string, maxLen int) string {
	if len(s) <= maxLen {
		return s
	}
	return s[:maxLen] + "..."
}
