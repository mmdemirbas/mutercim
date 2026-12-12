// Command ocrtool reads the gold set's region crops through mutercim's own
// ocr tool (internal/ocr), the code path the `ocr` stage uses, and writes
// the readings in the form score.py takes, twice: as the tool returned them
// and after ocr.PostProcess.
//
//	go run ./eval/altin/readers/ocrtool arsiv/altin-set arsiv/altin-set/readers/paddleocr-vl-tool
//
// Model inference is heavy: run it through ajans' heavy-run gate (see
// eval/altin/README.md, "Readers for the race"). It writes
//
//	OUT/raw/<page>.txt        the tool's text, `### region` blocks (textfile.py)
//	OUT/filtered/<page>.txt   the same after ocr.PostProcess
//	OUT/<page>.meta.json      timings, token-cap hits and warnings per region
//
// Like readers/common.py it reads every region of ARSIV/regions/<page>.json
// except separators, one crop at a time, and skips a page whose raw .txt
// exists unless -force, so a run that stops halfway can be started again.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"image"
	_ "image/png" // the crops are PNG
	"os"
	"os/signal"
	"path/filepath"
	"sort"
	"strings"
	"syscall"
	"time"

	"github.com/mmdemirbas/mutercim/internal/ocr"
)

// stopTimeout bounds stopping the tool's server at the end of a run.
const stopTimeout = 30 * time.Second

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "ocrtool:", err)
		os.Exit(1)
	}
}

func run() error {
	toolName := flag.String("tool", ocr.ToolPaddleOCRVL, "ocr.tool name")
	pagesFlag := flag.String("pages", "", "comma-separated page ids; default: every page under ARSIV/regions")
	force := flag.Bool("force", false, "read pages whose output already exists")
	flag.Parse()
	if flag.NArg() != 2 {
		return errors.New("usage: ocrtool [-tool T] [-pages a,b] [-force] ARSIV OUT")
	}
	arsiv, out := flag.Arg(0), flag.Arg(1)

	pages, err := pagesToRead(arsiv, out, *pagesFlag, *force)
	if err != nil {
		return err
	}
	if len(pages) == 0 {
		fmt.Println("nothing to read")
		return nil
	}
	tool := ocr.NewTool(*toolName)
	if tool == nil {
		return fmt.Errorf("unknown ocr tool %q", *toolName)
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()
	defer func() {
		stopCtx, stopCancel := context.WithTimeout(context.Background(), stopTimeout)
		defer stopCancel()
		if err := tool.Stop(stopCtx); err != nil {
			fmt.Fprintln(os.Stderr, "ocrtool: stop:", err)
		}
	}()
	if err := tool.Start(ctx); err != nil {
		return err
	}
	for _, dir := range []string{filepath.Join(out, "raw"), filepath.Join(out, "filtered")} {
		if err := os.MkdirAll(dir, 0o750); err != nil {
			return err
		}
	}
	for _, page := range pages {
		if err := readPage(ctx, tool, arsiv, out, page); err != nil {
			return fmt.Errorf("%s: %w", page, err)
		}
	}
	return nil
}

func pagesToRead(arsiv, out, pagesFlag string, force bool) ([]string, error) {
	var pages []string
	if pagesFlag != "" {
		pages = strings.Split(pagesFlag, ",")
	} else {
		specs, err := filepath.Glob(filepath.Join(arsiv, "regions", "*.json"))
		if err != nil {
			return nil, err
		}
		for _, s := range specs {
			pages = append(pages, strings.TrimSuffix(filepath.Base(s), ".json"))
		}
		sort.Strings(pages)
	}
	var todo []string
	for _, p := range pages {
		if _, err := os.Stat(filepath.Join(out, "raw", p+".txt")); err == nil && !force {
			continue
		}
		todo = append(todo, p)
	}
	return todo, nil
}

type regionSpec struct {
	ID   string `json:"id"`
	Type string `json:"type"`
}

type regionMeta struct {
	ID          string   `json:"id"`
	Type        string   `json:"type"`
	Size        [2]int   `json:"size"`
	Seconds     float64  `json:"seconds"`
	HitTokenCap bool     `json:"hit_token_cap"`
	Warnings    []string `json:"warnings,omitempty"`
}

func readPage(ctx context.Context, tool ocr.Tool, arsiv, out, page string) error {
	data, err := os.ReadFile(filepath.Join(arsiv, "regions", page+".json")) //nolint:gosec // G304: gold-set path given on the command line
	if err != nil {
		return err
	}
	var spec struct {
		Regions []regionSpec `json:"regions"`
	}
	if err := json.Unmarshal(data, &spec); err != nil {
		return fmt.Errorf("parse regions: %w", err)
	}
	var raw, filtered []string
	var metas []regionMeta
	model := ""
	start := time.Now()
	for _, r := range spec.Regions {
		if r.Type == "separator" {
			continue
		}
		crop := filepath.Join(arsiv, "crops", page, r.ID+".png")
		w, h, err := imageSize(crop)
		if err != nil {
			return err
		}
		t0 := time.Now()
		// The crop is the whole region: its box is the whole image.
		res, err := tool.RecognizeRegions(ctx, crop, []ocr.RegionInput{{ID: r.ID, BBox: [4]int{0, 0, w, h}}})
		if err != nil {
			return fmt.Errorf("region %s: %w", r.ID, err)
		}
		if len(res.Regions) != 1 {
			return fmt.Errorf("region %s: tool returned %d results", r.ID, len(res.Regions))
		}
		model = res.Model
		raw = append(raw, block(r.ID, res.Regions[0].Text))
		ocr.PostProcess(res)
		got := res.Regions[0]
		filtered = append(filtered, block(r.ID, got.Text))
		metas = append(metas, regionMeta{ID: r.ID, Type: r.Type, Size: [2]int{w, h},
			Seconds: time.Since(t0).Round(10 * time.Millisecond).Seconds(), HitTokenCap: got.HitTokenCap, Warnings: got.Warnings})
		fmt.Printf("%s %-4s %-12s %7.1fs %v\n", page, r.ID, r.Type, metas[len(metas)-1].Seconds, got.Warnings)
	}
	meta, err := json.MarshalIndent(map[string]any{
		"page": page, "seconds": time.Since(start).Round(10 * time.Millisecond).Seconds(),
		"tool": tool.Name(), "model": model, "regions": metas,
	}, "", " ")
	if err != nil {
		return err
	}
	// raw last: its presence marks the page done.
	if err := os.WriteFile(filepath.Join(out, page+".meta.json"), meta, 0o600); err != nil {
		return err
	}
	if err := os.WriteFile(filepath.Join(out, "filtered", page+".txt"), []byte(strings.Join(filtered, "\n")+"\n"), 0o600); err != nil {
		return err
	}
	return os.WriteFile(filepath.Join(out, "raw", page+".txt"), []byte(strings.Join(raw, "\n")+"\n"), 0o600)
}

// block writes one region as readers/common.py does: a `### id` line, then
// the text's lines stripped, blank ones left out.
func block(id, text string) string {
	lines := []string{"### " + id}
	for _, ln := range strings.Split(text, "\n") {
		if ln = strings.TrimSpace(ln); ln != "" {
			lines = append(lines, ln)
		}
	}
	return strings.Join(lines, "\n")
}

func imageSize(path string) (int, int, error) {
	f, err := os.Open(path) //nolint:gosec // G304: gold-set crop path
	if err != nil {
		return 0, 0, err
	}
	defer func() { _ = f.Close() }()
	cfg, _, err := image.DecodeConfig(f)
	if err != nil {
		return 0, 0, fmt.Errorf("%s: %w", path, err)
	}
	return cfg.Width, cfg.Height, nil
}
