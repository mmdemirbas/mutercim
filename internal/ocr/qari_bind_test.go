package ocr

import (
	"os"
	"os/exec"
	"path/filepath"
	"slices"
	"strings"
	"testing"
)

// The Qari server has no authentication, so nothing that starts it may offer it
// to the network.
func TestQariRunArgs_publishes_on_loopback_only(t *testing.T) {
	args := qariRunArgs(49152, DefaultQariImage)

	i := slices.Index(args, "-p")
	if i < 0 || i+1 >= len(args) {
		t.Fatalf("no -p in %v", args)
	}
	if got, want := args[i+1], "127.0.0.1:49152:8000"; got != want {
		t.Errorf("published as %q, want %q", got, want)
	}
	if args[len(args)-1] != DefaultQariImage {
		t.Errorf("image must stay last, got %v", args)
	}
}

// server.py runs directly on the host under the uv backend. Run each copy
// against stand-in modules and read the address it hands to Flask.
func TestQariServer_bind_address(t *testing.T) {
	python, err := exec.LookPath("python3")
	if err != nil {
		t.Skip("python3 not on PATH")
	}

	stubs := t.TempDir()
	empty := "def __getattr__(name):\n    return None\n"
	modules := map[string]string{
		"flask.py": "class Flask:\n" +
			"    def __init__(self, name): pass\n" +
			"    def route(self, *a, **k): return lambda f: f\n" +
			"    def run(self, host=None, **k): print('BOUND ' + str(host))\n" +
			"request = jsonify = None\n",
		"PIL.py":           empty,
		"torch.py":         empty,
		"transformers.py":  empty,
		"qwen_vl_utils.py": empty,
	}
	for name, body := range modules {
		if err := os.WriteFile(filepath.Join(stubs, name), []byte(body), 0o600); err != nil {
			t.Fatalf("write stub %s: %v", name, err)
		}
	}

	const hostCopy = "../../python-tools/qari-ocr/server.py"
	const imageCopy = "../../docker/qari-ocr/server.py"
	tests := []struct {
		name   string
		script string
		env    []string
		want   string
	}{
		{"uv backend", hostCopy, nil, "127.0.0.1"},
		{"uv backend ignores a generic HOST", hostCopy, []string{"HOST=0.0.0.0"}, "127.0.0.1"},
		{"image copy without the override", imageCopy, nil, "127.0.0.1"},
		{"inside the container", imageCopy, []string{"QARI_OCR_HOST=0.0.0.0"}, "0.0.0.0"},
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			cmd := exec.CommandContext(t.Context(), python, "-B", tt.script) //nolint:gosec // G204: fixed interpreter and repo paths
			cmd.Env = append([]string{"PYTHONPATH=" + stubs, "PATH=" + os.Getenv("PATH")}, tt.env...)
			out, err := cmd.CombinedOutput()
			if err != nil {
				t.Fatalf("run %s: %v\n%s", tt.script, err, out)
			}
			if !strings.Contains(string(out), "BOUND "+tt.want+"\n") {
				t.Errorf("want bind on %s, output:\n%s", tt.want, out)
			}
		})
	}

	// The container needs the override, or Docker cannot reach the server.
	dockerfile, err := os.ReadFile("../../docker/qari-ocr/Dockerfile")
	if err != nil {
		t.Fatalf("read Dockerfile: %v", err)
	}
	if !strings.Contains(string(dockerfile), "\nENV QARI_OCR_HOST=0.0.0.0\n") {
		t.Error("Dockerfile does not set QARI_OCR_HOST=0.0.0.0")
	}
}
