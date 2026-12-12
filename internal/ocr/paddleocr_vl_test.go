package ocr

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
)

// paddleAgainst returns a tool wired to a test server, as Start would leave it.
func paddleAgainst(t *testing.T, h http.HandlerFunc) *PaddleOCRVLTool {
	t.Helper()
	srv := httptest.NewServer(h)
	t.Cleanup(srv.Close)
	var port int
	if _, err := fmt.Sscanf(srv.URL, "http://127.0.0.1:%d", &port); err != nil {
		t.Fatalf("parse port: %v", err)
	}
	return &PaddleOCRVLTool{port: port, client: srv.Client()}
}

func testImage(t *testing.T) string {
	t.Helper()
	path := filepath.Join(t.TempDir(), "page.png")
	if err := createTestImage(path); err != nil {
		t.Fatalf("create test image: %v", err)
	}
	return path
}

func TestPaddleOCRVLTool_IsReady(t *testing.T) {
	tests := []struct {
		name   string
		status int
		body   string
		want   bool
	}{
		{"ready", http.StatusOK, `{"status":"ready"}`, true},
		{"loading", http.StatusServiceUnavailable, `{"status":"loading"}`, false},
		{"failed load", http.StatusInternalServerError, `{"status":"failed"}`, false},
		{"garbage", http.StatusOK, `not json`, false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			p := paddleAgainst(t, func(w http.ResponseWriter, _ *http.Request) {
				w.WriteHeader(tt.status)
				_, _ = w.Write([]byte(tt.body))
			})
			if got := p.IsReady(context.Background()); got != tt.want {
				t.Errorf("IsReady = %v, want %v", got, tt.want)
			}
		})
	}
}

func TestPaddleOCRVLTool_not_started(t *testing.T) {
	p := NewPaddleOCRVLTool()
	ctx := context.Background()
	if p.IsReady(ctx) {
		t.Error("IsReady before Start should be false")
	}
	if _, err := p.RecognizeFullPage(ctx, "x.png"); !errors.Is(err, errNotStarted) {
		t.Errorf("RecognizeFullPage before Start: err = %v, want errNotStarted", err)
	}
	if _, err := p.RecognizeRegions(ctx, "x.png", nil); !errors.Is(err, errNotStarted) {
		t.Errorf("RecognizeRegions before Start: err = %v, want errNotStarted", err)
	}
	if err := p.Stop(ctx); err != nil {
		t.Errorf("Stop before Start: %v", err)
	}
}

func TestPaddleOCRVLTool_RecognizeRegions_sends_boxes_and_reads_results(t *testing.T) {
	var gotRegions []map[string]any
	p := paddleAgainst(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/ocr/regions" || r.Method != http.MethodPost {
			http.NotFound(w, r)
			return
		}
		if _, _, err := r.FormFile("image"); err != nil {
			http.Error(w, "no image", http.StatusBadRequest)
			return
		}
		_ = json.Unmarshal([]byte(r.FormValue("regions")), &gotRegions)
		_, _ = w.Write([]byte(`{"results":[
			{"id":"r1","text":"نص","elapsed_ms":500,"hit_token_cap":false},
			{"id":"r2","text":"طويل","elapsed_ms":600,"hit_token_cap":true}],
			"model":"PaddlePaddle/PaddleOCR-VL-1.8@104b2c07","total_elapsed_ms":1100}`))
	})
	res, err := p.RecognizeRegions(context.Background(), testImage(t), []RegionInput{
		{ID: "r1", BBox: [4]int{10, 20, 100, 80}},
		{ID: "r2", BBox: [4]int{10, 100, 100, 200}},
	})
	if err != nil {
		t.Fatalf("RecognizeRegions: %v", err)
	}
	if len(gotRegions) != 2 || gotRegions[1]["id"] != "r2" || fmt.Sprint(gotRegions[1]["bbox"]) != "[10 100 100 200]" {
		t.Errorf("server got regions %v", gotRegions)
	}
	want := []RegionResult{
		{ID: "r1", Text: "نص", ElapsedMs: 500},
		{ID: "r2", Text: "طويل", ElapsedMs: 600, HitTokenCap: true},
	}
	if fmt.Sprint(res.Regions) != fmt.Sprint(want) {
		t.Errorf("Regions = %+v, want %+v", res.Regions, want)
	}
	if res.Model != "PaddlePaddle/PaddleOCR-VL-1.8@104b2c07" || res.TotalMs != 1100 {
		t.Errorf("Model, TotalMs = %q, %d", res.Model, res.TotalMs)
	}
}

func TestPaddleOCRVLTool_RecognizeFullPage(t *testing.T) {
	p := paddleAgainst(t, func(w http.ResponseWriter, r *http.Request) {
		if r.URL.Path != "/ocr" {
			http.NotFound(w, r)
			return
		}
		_, _ = w.Write([]byte(`{"text":"صفحة","model":"m","elapsed_ms":900,"hit_token_cap":true}`))
	})
	res, err := p.RecognizeFullPage(context.Background(), testImage(t))
	if err != nil {
		t.Fatalf("RecognizeFullPage: %v", err)
	}
	if res.FullText != "صفحة" || !res.FullTextHitTokenCap || res.Model != "m" || res.TotalMs != 900 {
		t.Errorf("result = %+v", res)
	}
}

func TestPaddleOCRVLTool_server_error_is_reported(t *testing.T) {
	p := paddleAgainst(t, func(w http.ResponseWriter, _ *http.Request) {
		http.Error(w, `{"error":"bad regions: bbox [1, 1, 1, 1] is empty"}`, http.StatusBadRequest)
	})
	_, err := p.RecognizeRegions(context.Background(), testImage(t), []RegionInput{{ID: "r1", BBox: [4]int{1, 1, 1, 1}}})
	if err == nil || !strings.Contains(err.Error(), "status 400") || !strings.Contains(err.Error(), "bbox") {
		t.Errorf("err = %v, want the status and the server's message", err)
	}
}

func TestPaddleOCRVLTool_missing_image(t *testing.T) {
	p := paddleAgainst(t, func(w http.ResponseWriter, _ *http.Request) {})
	if _, err := p.RecognizeFullPage(context.Background(), filepath.Join(t.TempDir(), "none.png")); err == nil {
		t.Error("want an error for a missing image")
	}
}

func TestPaddleOCRVLTool_bad_json(t *testing.T) {
	p := paddleAgainst(t, func(w http.ResponseWriter, _ *http.Request) { _, _ = w.Write([]byte("{")) })
	if _, err := p.RecognizeFullPage(context.Background(), testImage(t)); err == nil {
		t.Error("want a decode error")
	}
}
