package cli

import (
	"context"
	"errors"
	"log/slog"
	"testing"

	"github.com/mmdemirbas/mutercim/internal/ocr"
)

// stopRecorder is an OCR tool that records how Stop was called.
type stopRecorder struct {
	stops  int
	ctxErr error
	err    error
}

func (s *stopRecorder) Name() string                   { return "recorder" }
func (s *stopRecorder) Start(_ context.Context) error  { return nil }
func (s *stopRecorder) IsReady(_ context.Context) bool { return true }
func (s *stopRecorder) Stop(ctx context.Context) error {
	s.stops++
	s.ctxErr = ctx.Err()
	return s.err
}
func (s *stopRecorder) RecognizeRegions(_ context.Context, _ string, _ []ocr.RegionInput) (*ocr.Result, error) {
	return &ocr.Result{}, nil
}
func (s *stopRecorder) RecognizeFullPage(_ context.Context, _ string) (*ocr.Result, error) {
	return &ocr.Result{}, nil
}

func TestStopOCRTool_stops_with_a_live_context(t *testing.T) {
	// stopOCRTool takes no context: a run cut short by Ctrl-C must still wait
	// for the model server to exit.

	tool := &stopRecorder{}
	stopOCRTool(tool, slog.Default())
	if tool.stops != 1 {
		t.Fatalf("Stop called %d times, want 1", tool.stops)
	}
	if tool.ctxErr != nil {
		t.Errorf("Stop got a finished context (%v); it must be able to wait for the server", tool.ctxErr)
	}
}

func TestStopOCRTool_logs_a_failed_stop_and_returns(t *testing.T) {
	tool := &stopRecorder{err: errors.New("still running")}
	stopOCRTool(tool, slog.Default()) // must not panic or block
	if tool.stops != 1 {
		t.Errorf("Stop called %d times, want 1", tool.stops)
	}
}

func TestNewTool_for_every_valid_ocr_tool(t *testing.T) {
	// Every non-empty ocr.tool value the config accepts must build a tool,
	// or the CLI would fail with "unknown OCR tool" after validation passed.
	if ocr.NewTool("paddleocr-vl") == nil {
		t.Error(`ocr.NewTool("paddleocr-vl") = nil`)
	}
}
