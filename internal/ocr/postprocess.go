package ocr

import (
	"regexp"
	"strings"
	"unicode"

	"github.com/mmdemirbas/mutercim/internal/model"
)

// PostProcess cleans the text of every region (or the full-page text) in
// place and sets each region's warnings. It removes what the December 2026
// reading race found PaddleOCR-VL-1.8 adding that the page does not hold
// (eval/altin/RESULTS-2026-12.md, "Error classes per reader"):
//
//   - the running head's horizontal rule, read as a row of `_` or `.`
//     (CleanRuleLines);
//   - page numbers written as LaTeX, such as `\(= [130]\)` (CleanLatexPageNumbers).
//
// It also marks a region that holds an honorific glyph with
// model.OCRWarningHonorific and one whose reading stopped at the token cap
// with model.OCRWarningTokenCap. Glyphs are never changed: text alone cannot
// tell ﵁ from ﷺ.
func PostProcess(r *Result) {
	if r == nil {
		return
	}
	for i := range r.Regions {
		reg := &r.Regions[i]
		reg.Text = CleanText(reg.Text)
		if HasHonorificGlyph(reg.Text) {
			reg.Warnings = appendUnique(reg.Warnings, model.OCRWarningHonorific)
		}
		if reg.HitTokenCap {
			reg.Warnings = appendUnique(reg.Warnings, model.OCRWarningTokenCap)
		}
	}
	r.FullText = CleanText(r.FullText)
	if HasHonorificGlyph(r.FullText) {
		r.FullTextWarnings = appendUnique(r.FullTextWarnings, model.OCRWarningHonorific)
	}
	if r.FullTextHitTokenCap {
		r.FullTextWarnings = appendUnique(r.FullTextWarnings, model.OCRWarningTokenCap)
	}
}

// CleanText applies every text filter of PostProcess, line by line.
func CleanText(s string) string {
	if s == "" {
		return s
	}
	lines := strings.Split(s, "\n")
	out := lines[:0]
	for _, line := range lines {
		cleaned := CleanLatexPageNumbers(CleanRuleLines(line))
		if cleaned == "" && strings.TrimSpace(line) != "" {
			continue // the line held nothing but a rule
		}
		out = append(out, cleaned)
	}
	return strings.Join(out, "\n")
}

// minRuleRun is the number of rule characters from which a run inside a line
// is read as a drawn rule rather than punctuation. A real ellipsis or dash
// takes three or fewer; the three rules in the race's output ran to 48
// characters and more. Ten keeps a wide margin on both sides.
const minRuleRun = 10

// isRuleChar reports whether r is a character PaddleOCR-VL writes for a
// drawn horizontal rule: underscore, full stop, hyphen, en and em dash,
// ellipsis, Arabic tatweel.
func isRuleChar(r rune) bool {
	switch r {
	case '_', '.', '-', '–', '—', '…', 'ـ':
		return true
	}
	return false
}

// CleanRuleLines removes the running head's rule from one line of OCR text.
// A line made only of rule characters and spaces becomes empty. Inside text,
// a run of at least minRuleRun (10) rule characters (spaces between them allowed) is
// replaced by one space; a shorter run, a real ellipsis or dash, stays. A run
// made only of tatweel that touches a letter is kashida, the stretching of a
// word, and stays.
//
//nolint:cyclop // one pass over the runes with the run bookkeeping inline
func CleanRuleLines(line string) string {
	rs := []rune(line)
	if isOnlyRule(rs) {
		return ""
	}
	var b strings.Builder
	changed := false
	for i := 0; i < len(rs); {
		if !isRuleChar(rs[i]) {
			b.WriteRune(rs[i])
			i++
			continue
		}
		// A run: rule characters, possibly with spaces between them, that
		// starts and ends on a rule character.
		end, count, onlyTatweel := i, 0, true
		for j := i; j < len(rs) && (isRuleChar(rs[j]) || rs[j] == ' '); j++ {
			if isRuleChar(rs[j]) {
				end = j + 1
				count++
				if rs[j] != 'ـ' {
					onlyTatweel = false
				}
			}
		}
		kashida := onlyTatweel && (touchesLetter(rs, i-1) || touchesLetter(rs, end))
		if count >= minRuleRun && !kashida {
			b.WriteRune(' ')
			changed = true
		} else {
			b.WriteString(string(rs[i:end]))
		}
		i = end
	}
	if !changed {
		return line
	}
	return strings.Join(strings.Fields(b.String()), " ")
}

func isOnlyRule(rs []rune) bool {
	seen := false
	for _, r := range rs {
		switch {
		case isRuleChar(r):
			seen = true
		case !unicode.IsSpace(r):
			return false
		}
	}
	return seen
}

func touchesLetter(rs []rune, i int) bool {
	return i >= 0 && i < len(rs) && unicode.IsLetter(rs[i])
}

// latexMath matches a line that is one LaTeX math span: \( \), \[ \], $ $
// or $$ $$.
var latexMath = regexp.MustCompile(`^\s*(?:\\\((.*)\\\)|\\\[(.*)\\\]|\$\$(.*)\$\$|\$(.*)\$)\s*$`)

// latexCommand matches a LaTeX control word such as \left or \mathbf.
var latexCommand = regexp.MustCompile(`\\[A-Za-z]+`)

// digitRun matches a run of ASCII or Arabic-Indic digits.
var digitRun = regexp.MustCompile(`[0-9\x{0660}-\x{0669}\x{06F0}-\x{06F9}]+`)

// CleanLatexPageNumbers reduces a line that is a LaTeX math span holding one
// number and nothing but brackets, `=`, dashes and LaTeX commands, such as
// `\(= [130]\)` or `\(\left(139\right)=\)`, to the number's digits. Any other
// line, including real math with letters or a second number, is returned
// unchanged.
func CleanLatexPageNumbers(line string) string {
	m := latexMath.FindStringSubmatch(line)
	if m == nil {
		return line
	}
	body := m[1] + m[2] + m[3] + m[4]
	nums := digitRun.FindAllString(body, -1)
	if len(nums) != 1 {
		return line
	}
	rest := latexCommand.ReplaceAllString(body, "")
	rest = strings.Replace(rest, nums[0], "", 1)
	if strings.Trim(rest, " {}[]()=-–—|.,:") != "" {
		return line
	}
	return nums[0]
}

// HasHonorificGlyph reports whether s holds an honorific ligature or sign:
// U+FD40–FD4F (﵀ ﵁ ﵂ ﵃ ...), ﷺ ﷻ ﷾ ﷿ (U+FDFA, U+FDFB, U+FDFE, U+FDFF) or the
// small signs U+0610–0613 (ؐ ؑ ؒ ؓ).
func HasHonorificGlyph(s string) bool {
	for _, r := range s {
		switch {
		case r >= 0xFD40 && r <= 0xFD4F,
			r == 0xFDFA, r == 0xFDFB, r == 0xFDFE, r == 0xFDFF,
			r >= 0x0610 && r <= 0x0613:
			return true
		}
	}
	return false
}

func appendUnique(list []string, v string) []string {
	for _, x := range list {
		if x == v {
			return list
		}
	}
	return append(list, v)
}
