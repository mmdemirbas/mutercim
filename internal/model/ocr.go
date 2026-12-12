package model

// OCRPage is the output of the OCR phase for a single page.
// It stores extracted text per region (if layout data was available)
// or full-page text (if no layout data).
type OCRPage struct {
	Version    string      `json:"version"`
	PageNumber int         `json:"page_number"`
	Tool       string      `json:"tool"`
	Model      string      `json:"model"`
	ElapsedMs  int         `json:"elapsed_ms"`
	Regions    []OCRRegion `json:"regions,omitempty"`
	FullText   string      `json:"full_text,omitempty"`
	// Warnings are OCRRegion's Warnings for FullText.
	Warnings []string `json:"warnings,omitempty"`
}

// OCRRegion stores OCR text for a single layout region.
type OCRRegion struct {
	ID        string `json:"id"`
	Text      string `json:"text"`
	ElapsedMs int    `json:"elapsed_ms"`
	// Warnings name what a person (or a second reader) should check in this
	// region: OCRWarningHonorific, OCRWarningTokenCap.
	Warnings []string `json:"warnings,omitempty"`
}

// OCRReport stores summary statistics for the OCR phase.
type OCRReport struct {
	Tool            string `json:"tool"`
	Model           string `json:"model"`
	PagesProcessed  int    `json:"pages_processed"`
	PagesFailed     int    `json:"pages_failed"`
	AvgMs           int    `json:"avg_ms"`
	TotalCharacters int    `json:"total_characters"`
}

// OCR warnings set per region by the ocr stage's post-processing.
const (
	// OCRWarningHonorific marks a region holding an honorific glyph
	// (U+FD40-FD4F, U+FDFA, U+FDFB, U+FDFE, U+FDFF, U+0610-0613).
	// PaddleOCR-VL-1.8 reads ﵁ as ﷺ, and text alone cannot tell which one
	// the page has: the glyph needs a check against the image.
	OCRWarningHonorific = "honorific"
	// OCRWarningTokenCap marks a region whose reading stopped at the
	// model's token limit; its end may be missing.
	OCRWarningTokenCap = "token-cap"
)
