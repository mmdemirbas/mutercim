package ocr

import (
	"reflect"
	"strings"
	"testing"

	"github.com/mmdemirbas/mutercim/internal/model"
)

func TestCleanRuleLines(t *testing.T) {
	rule48 := strings.Repeat("_", 48)
	dots := strings.Repeat(".", 60)
	tests := []struct {
		name string
		in   string
		want string
	}{
		{"empty", "", ""},
		{"plain text unchanged", "حرف الألف مع الصاد", "حرف الألف مع الصاد"},
		{"underscore rule between the running head's words", "الأنفاس " + rule48 + " حرف الألف مع الصاد", "الأنفاس حرف الألف مع الصاد"},
		{"dot rule after the head", "حرف الياء" + dots, "حرف الياء"},
		{"dot rule glued to the word", "الألف مع النون المشددة" + dots, "الألف مع النون المشددة"},
		{"rule with spaces inside", "باب . . . . . . . . . . . . الأول", "باب الأول"},
		{"mixed rule characters", "أ —————_____----- ب", "أ ب"},
		{"line that is only a rule", rule48, ""},
		{"line that is only a short rule", " - - ", ""},
		{"riyaz-121 ellipsis kept", "لحكم الله تعالى...", "لحكم الله تعالى..."},
		{"ellipsis character kept", "قال … ثم", "قال … ثم"},
		{"dash in a hadith number kept", "١٥٧ - الثاني", "١٥٧ - الثاني"},
		{"nine dots stay: below the threshold", "قال.........ثم", "قال.........ثم"},
		{"ten dots go", "قال..........ثم", "قال ثم"},
		{"kashida run touching letters kept", "حـــــــــــــــرف", "حـــــــــــــــرف"},
		{"tatweel rule between spaces removed", "حرف ـــــــــــــــــــــــ الألف", "حرف الألف"},
		{"spacing of untouched lines kept", "  قال  ثم ", "  قال  ثم "},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := CleanRuleLines(tt.in); got != tt.want {
				t.Errorf("CleanRuleLines(%q) = %q, want %q", tt.in, got, tt.want)
			}
		})
	}
}

func TestCleanLatexPageNumbers(t *testing.T) {
	tests := []struct {
		name string
		in   string
		want string
	}{
		{"riyaz-130 form", `\(= [130]\)`, "130"},
		{"riyaz-139 form", `\(\left(139\right)=\)`, "139"},
		{"dollar span", "$12$", "12"},
		{"display span", `\[ 45 \]`, "45"},
		{"double dollar with command", `$$\mathbf{7}$$`, "7"},
		{"arabic-indic digits", `\(١٢١\)`, "١٢١"},
		{"spaces around", `  \( = [130] \)  `, "130"},
		{"plain number unchanged", "130", "130"},
		{"text unchanged", "قال الله تعالى", "قال الله تعالى"},
		{"real math with a letter unchanged", "$x^2$", "$x^2$"},
		{"two numbers unchanged", `\(12 = 13\)`, `\(12 = 13\)`},
		{"no number unchanged", `\(=\)`, `\(=\)`},
		{"math inside text unchanged", `see \(12\) here`, `see \(12\) here`},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := CleanLatexPageNumbers(tt.in); got != tt.want {
				t.Errorf("CleanLatexPageNumbers(%q) = %q, want %q", tt.in, got, tt.want)
			}
		})
	}
}

func TestHasHonorificGlyph(t *testing.T) {
	tests := []struct {
		name string
		in   string
		want bool
	}{
		{"empty", "", false},
		{"plain text", "عن أبي هريرة قال", false},
		{"salla glyph U+FDFA", "رسول الله ﷺ قال", true},
		{"jalla U+FDFB", "الله ﷻ", true},
		{"radiya glyph U+FD41", "عن أبي هريرة ﵁", true},
		{"U+FD40 start of range", "﵀", true},
		{"U+FD4F end of range", "﵏", true},
		{"U+FD50 outside the range", "ﵐ", false},
		{"U+FDFE", "﷾", true},
		{"U+FDFF", "﷿", true},
		{"U+FDFC rial sign is not an honorific", "﷼", false},
		{"small sign U+0610", "محمدؐ", true},
		{"small sign U+0613", "ؓ", true},
		{"U+0614 outside", "ؔ", false},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := HasHonorificGlyph(tt.in); got != tt.want {
				t.Errorf("HasHonorificGlyph(%q) = %v, want %v", tt.in, got, tt.want)
			}
		})
	}
}

func TestCleanText(t *testing.T) {
	tests := []struct {
		name string
		in   string
		want string
	}{
		{"empty", "", ""},
		{"rule-only line dropped, others kept", "الأنفاس\n" + strings.Repeat("_", 30) + "\nحرف الألف", "الأنفاس\nحرف الألف"},
		{"blank lines of the reading kept", "أ\n\nب", "أ\n\nب"},
		{"latex page number line reduced", "متن\n" + `\(= [130]\)`, "متن\n130"},
		{"whole region is a rule", strings.Repeat(".", 40), ""},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			if got := CleanText(tt.in); got != tt.want {
				t.Errorf("CleanText(%q) = %q, want %q", tt.in, got, tt.want)
			}
		})
	}
}

func TestPostProcess_regions(t *testing.T) {
	r := &Result{Regions: []RegionResult{
		{ID: "r01", Text: "الأنفاس " + strings.Repeat("_", 48) + " حرف الألف مع الصاد"},
		{ID: "r02", Text: "عن أبي هريرة ﷺ قال"},
		{ID: "r03", Text: "قال", HitTokenCap: true},
		{ID: "r04", Text: `\(\left(139\right)=\)`},
		{ID: "r05", Text: "ﷺ", Warnings: []string{model.OCRWarningHonorific}},
	}}
	PostProcess(r)
	want := []RegionResult{
		{ID: "r01", Text: "الأنفاس حرف الألف مع الصاد"},
		// The glyph is flagged, never changed: ﵁ and ﷺ look alike to the model.
		{ID: "r02", Text: "عن أبي هريرة ﷺ قال", Warnings: []string{model.OCRWarningHonorific}},
		{ID: "r03", Text: "قال", HitTokenCap: true, Warnings: []string{model.OCRWarningTokenCap}},
		{ID: "r04", Text: "139"},
		// Running twice does not add the warning twice.
		{ID: "r05", Text: "ﷺ", Warnings: []string{model.OCRWarningHonorific}},
	}
	if !reflect.DeepEqual(r.Regions, want) {
		t.Errorf("PostProcess regions =\n%+v\nwant\n%+v", r.Regions, want)
	}
}

func TestPostProcess_fullText(t *testing.T) {
	r := &Result{FullText: "حرف الياء" + strings.Repeat(".", 50) + "\nﷺ", FullTextHitTokenCap: true}
	PostProcess(r)
	if r.FullText != "حرف الياء\nﷺ" {
		t.Errorf("FullText = %q", r.FullText)
	}
	want := []string{model.OCRWarningHonorific, model.OCRWarningTokenCap}
	if !reflect.DeepEqual(r.FullTextWarnings, want) {
		t.Errorf("FullTextWarnings = %v, want %v", r.FullTextWarnings, want)
	}
}

func TestPostProcess_nil(t *testing.T) {
	PostProcess(nil) // must not panic
}
