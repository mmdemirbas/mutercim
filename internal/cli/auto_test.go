package cli

import (
	"os"
	"path/filepath"
	"testing"

	"github.com/mmdemirbas/mutercim/internal/config"
	"github.com/mmdemirbas/mutercim/internal/workspace"
)

func TestHasPhaseOutput_empty_workspace(t *testing.T) {
	dir := t.TempDir()
	ws := &workspace.Workspace{Root: dir}
	cfg := &config.Config{
		Translate: config.TranslateConfig{Languages: []string{"tr"}},
	}

	for _, p := range []phase{phaseCut, phaseRead, phaseSolve, phaseTranslate} {
		if hasPhaseOutput(p, ws, cfg) {
			t.Errorf("hasPhaseOutput(%s) = true for empty workspace", phaseName(p))
		}
	}
}

// writeTestFiles creates dir and an empty JSON object in each named file.
func writeTestFiles(t *testing.T, dir string, names ...string) {
	t.Helper()
	if err := os.MkdirAll(dir, 0750); err != nil {
		t.Fatal(err)
	}
	for _, name := range names {
		if err := os.WriteFile(filepath.Join(dir, name), []byte("{}"), 0600); err != nil {
			t.Fatal(err)
		}
	}
}

func TestHasPhaseOutput_with_data(t *testing.T) {
	dir := t.TempDir()
	ws := &workspace.Workspace{Root: dir}
	cfg := &config.Config{
		Translate: config.TranslateConfig{Languages: []string{"tr"}},
	}

	// Each phase gets its output and completion marker in pipeline order.
	phases := []struct {
		p     phase
		dir   string
		first string
	}{
		{phaseCut, filepath.Join(dir, "cut", "TestBook"), "001.png"},
		{phaseRead, filepath.Join(dir, "read", "TestBook"), "001.json"},
		{phaseSolve, filepath.Join(dir, "solve", "TestBook"), "001.json"},
		{phaseTranslate, filepath.Join(dir, "translate", "tr", "TestBook"), "001.json"},
	}
	for _, ph := range phases {
		if hasPhaseOutput(ph.p, ws, cfg) {
			t.Errorf("hasPhaseOutput(%s) = true before creating its output", phaseName(ph.p))
		}
		writeTestFiles(t, ph.dir, ph.first, "report.json")
		if !hasPhaseOutput(ph.p, ws, cfg) {
			t.Errorf("hasPhaseOutput(%s) = false after creating output with report.json", phaseName(ph.p))
		}
	}
}

func TestHasPhaseOutput_translate_multiple_langs(t *testing.T) {
	dir := t.TempDir()
	ws := &workspace.Workspace{Root: dir}
	cfg := &config.Config{
		Translate: config.TranslateConfig{Languages: []string{"tr", "en"}},
	}

	// No output for any language
	if hasPhaseOutput(phaseTranslate, ws, cfg) {
		t.Error("hasPhaseOutput(translate) = true with no translated output")
	}

	// Output for one language with report.json is sufficient
	translatedDir := filepath.Join(dir, "translate", "en", "TestBook")
	if err := os.MkdirAll(translatedDir, 0750); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(translatedDir, "001.json"), []byte("{}"), 0600); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(translatedDir, "report.json"), []byte("{}"), 0600); err != nil {
		t.Fatal(err)
	}
	if !hasPhaseOutput(phaseTranslate, ws, cfg) {
		t.Error("hasPhaseOutput(translate) = false when one target lang has output with report.json")
	}
}

func TestHasReport(t *testing.T) {
	dir := t.TempDir()
	check := func(target string, want bool, what string) {
		t.Helper()
		if got := hasReport(target); got != want {
			t.Errorf("hasReport = %v for %s, want %v", got, what, want)
		}
	}

	check(filepath.Join(dir, "nope"), false, "non-existent dir")

	emptyDir := filepath.Join(dir, "empty")
	writeTestFiles(t, emptyDir)
	check(emptyDir, false, "empty dir")

	// Files but no report.json simulates an interrupted phase.
	subDir := filepath.Join(emptyDir, "input1")
	writeTestFiles(t, subDir, "001.json")
	check(emptyDir, false, "dir without report.json")

	writeTestFiles(t, subDir, "report.json")
	check(emptyDir, true, "dir with report.json in subdirectory")

	// The cut phase writes report.json directly.
	cutDir := filepath.Join(dir, "cut")
	writeTestFiles(t, cutDir, "report.json")
	check(cutDir, true, "dir with report.json directly")
}

func TestPhaseName(t *testing.T) {
	tests := []struct {
		p    phase
		want string
	}{
		{phaseCut, "cut"},
		{phaseRead, "read"},
		{phaseSolve, "solve"},
		{phaseTranslate, "translate"},
		{phaseWrite, "write"},
		{phase(99), "unknown"},
	}
	for _, tt := range tests {
		if got := phaseName(tt.p); got != tt.want {
			t.Errorf("phaseName(%d) = %q, want %q", tt.p, got, tt.want)
		}
	}
}
