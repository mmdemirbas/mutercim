// Package ocr provides OCR tool implementations for text extraction from page images.
// OCR tools are specialized single-purpose engines (not LLM providers) that extract
// text from images, optionally using layout regions to crop and OCR each region independently.
package ocr

import (
	"context"
	"errors"
)

// ErrDisabled is returned when the OCR tool is disabled (no-op tool).
var ErrDisabled = errors.New("ocr is disabled")

// RegionInput is a region to OCR, with its bounding box from the layout phase.
type RegionInput struct {
	ID   string
	BBox [4]int // x1, y1, x2, y2
}

// RegionResult is the OCR result for a single region.
type RegionResult struct {
	ID        string
	Text      string
	ElapsedMs int
	// HitTokenCap is true when the reading stopped at the model's token
	// limit, so the end of the region may be missing.
	HitTokenCap bool
	// Warnings are set by PostProcess (model.OCRWarning* values).
	Warnings []string
}

// Result is the full OCR result for a page.
type Result struct {
	Regions  []RegionResult // populated when layout regions are provided
	FullText string         // populated when no layout regions (full page OCR)
	// FullTextHitTokenCap and FullTextWarnings are RegionResult's
	// HitTokenCap and Warnings for FullText.
	FullTextHitTokenCap bool
	FullTextWarnings    []string
	Model               string
	TotalMs             int
}

// Tool is the interface for OCR implementations.
type Tool interface {
	// Name returns the tool identifier (e.g. "paddleocr-vl").
	Name() string
	// Start starts the OCR tool (e.g. launches its model server).
	Start(ctx context.Context) error
	// Stop stops the OCR tool and everything Start launched.
	Stop(ctx context.Context) error
	// IsReady reports whether the OCR tool is ready to accept requests.
	IsReady(ctx context.Context) bool
	// RecognizeRegions OCRs cropped regions from a page image.
	RecognizeRegions(ctx context.Context, imagePath string, regions []RegionInput) (*Result, error)
	// RecognizeFullPage OCRs an entire page image when no layout regions are available.
	RecognizeFullPage(ctx context.Context, imagePath string) (*Result, error)
}

// NewTool creates an OCR tool by name. Known names: "paddleocr-vl".
// Returns nil for empty or unknown names (OCR disabled).
func NewTool(name string) Tool {
	switch name {
	case ToolPaddleOCRVL:
		return NewPaddleOCRVLTool()
	default:
		return nil
	}
}
