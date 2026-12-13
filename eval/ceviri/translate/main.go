// Command translate runs the gold set's settled Arabic pages through
// mutercim's own translate stage with one local ollama model, and records
// the translations with their timings.
//
//	go run ./eval/ceviri/translate -model gemma3:27b arsiv/altin-set/final arsiv/ceviri/runs/gemma3-27b
//
// The prompt is the stage's: solver.SolvePage picks the glossary entries
// whose Arabic appears on the page, and translation.Translator builds the
// system and user prompts, parses the JSON answer and maps it onto the
// regions. Only the provider is the harness's own: a copy of
// provider.OllamaProvider.Translate that sends the same messages (model,
// system and user message, stream false) and keeps ollama's token counts and
// durations, which the stage's provider discards.
//
// One deliberate difference from the stage: the request sets
// options.num_ctx and keep_alive. The stage sends no options, so ollama 0.40
// gives the model its full trained context (131072 tokens for Gemma 3,
// 262144 for Gemma 4); for gemma4:31b that made llama-server hold 31.7 GB
// and pushed the Mac into swap. num_ctx is the same for every model, so the
// speeds compare; keep_alive lets the model unload when a batch stops.
//
// Model inference is heavy: run it through ajans' heavy-run gate (see
// eval/ceviri/RESULTS-2026-12.md, "How to run"). It writes
//
//	OUT/<page>.json   the translated page, the raw answer, the prompt and the timings
//	OUT/run.json      the model's digest, load time, memory and context length
//
// It skips a page whose OUT/<page>.json exists unless -force, so a run that
// stops halfway can be started again, and unloads the model when it ends.
package main

import (
	"context"
	"encoding/json"
	"errors"
	"flag"
	"fmt"
	"log/slog"
	"os"
	"os/signal"
	"path/filepath"
	"sort"
	"strings"
	"syscall"
	"time"

	"github.com/mmdemirbas/mutercim/internal/apiclient"
	"github.com/mmdemirbas/mutercim/internal/knowledge"
	"github.com/mmdemirbas/mutercim/internal/model"
	"github.com/mmdemirbas/mutercim/internal/solver"
	"github.com/mmdemirbas/mutercim/internal/translation"
)

// The settings the translate stage uses for a local provider
// (internal/cli/read.go clientTimeout, config write.expand_sources default).
const (
	requestTimeout = 10 * time.Minute
	expandSources  = true
	sourceLang     = "ar"
	targetLang     = "tr"
)

func main() {
	if err := run(); err != nil {
		fmt.Fprintln(os.Stderr, "translate:", err)
		os.Exit(1)
	}
}

func run() error {
	modelName := flag.String("model", "", "ollama model tag")
	glossary := flag.String("glossary", "config/glossary.yaml", "glossary file or directory")
	pagesFlag := flag.String("pages", "", "comma-separated page ids; default: every page in FINAL")
	force := flag.Bool("force", false, "translate pages whose output already exists")
	numCtx := flag.Int("num-ctx", 8192, "options.num_ctx sent with every request (the stage sends none)")
	keepAlive := flag.String("keep-alive", "2m", "keep_alive sent with every request")
	flag.Parse()
	if flag.NArg() != 2 || *modelName == "" {
		return errors.New("usage: translate -model TAG [-glossary F] [-pages a,b] [-force] FINAL OUT")
	}
	final, out := flag.Arg(0), flag.Arg(1)
	pages, err := pagesToTranslate(final, out, *pagesFlag, *force)
	if err != nil {
		return err
	}
	if len(pages) == 0 {
		fmt.Println("nothing to translate")
		return nil
	}
	if err := os.MkdirAll(out, 0o750); err != nil {
		return err
	}
	k, err := knowledge.Load([]string{*glossary}, "")
	if err != nil {
		return err
	}
	ctx, cancel := signal.NotifyContext(context.Background(), os.Interrupt, syscall.SIGTERM)
	defer cancel()

	logger := slog.New(slog.NewTextHandler(os.Stderr, nil))
	rec := newRecorder(*modelName, *numCtx, *keepAlive, logger)
	defer func() {
		if err := rec.unload(); err != nil {
			fmt.Fprintln(os.Stderr, "translate: unload:", err)
		}
	}()
	return translateAll(ctx, rec, k, logger, final, out, pages)
}

func translateAll(ctx context.Context, rec *recorder, k *knowledge.Knowledge, logger *slog.Logger, final, out string, pages []string) error {
	info, err := rec.load(ctx)
	if err != nil {
		return err
	}
	stopSampler := rec.sampleMemory(ctx, &info)
	slv := solver.NewSolver(k, sourceLang, logger)
	tr := translation.NewTranslator(rec, k, expandSources, []string{sourceLang}, targetLang, logger)
	started := time.Now()
	for _, page := range pages {
		if err := translatePage(ctx, rec, slv, tr, final, out, page); err != nil {
			stopSampler()
			return fmt.Errorf("%s: %w", page, err)
		}
	}
	stopSampler()
	info.PagesSeconds = time.Since(started).Seconds()
	info.Pages = pages
	return writeJSON(filepath.Join(out, "run.json"), info)
}

func pagesToTranslate(final, out, pagesFlag string, force bool) ([]string, error) {
	var pages []string
	if pagesFlag != "" {
		pages = strings.Split(pagesFlag, ",")
	} else {
		files, err := filepath.Glob(filepath.Join(final, "*.json"))
		if err != nil {
			return nil, err
		}
		for _, f := range files {
			pages = append(pages, strings.TrimSuffix(filepath.Base(f), ".json"))
		}
		sort.Strings(pages)
	}
	var todo []string
	for _, p := range pages {
		if _, err := os.Stat(filepath.Join(out, p+".json")); err == nil && !force {
			continue
		}
		todo = append(todo, p)
	}
	return todo, nil
}

// goldPage is the part of a gold-set final/<page>.json this harness reads.
type goldPage struct {
	Page   string `json:"page"`
	Source struct {
		Page int `json:"page"`
	} `json:"source"`
	Regions []struct {
		ID    string `json:"id"`
		Type  string `json:"type"`
		Order int    `json:"order"`
		Box   [4]int `json:"box"`
		Text  string `json:"text"`
	} `json:"regions"`
}

// stageType maps the gold set's region types onto the ones the read stage
// emits (model.RegionType*): its layout has no body/matn/heading split, and
// every text block of a page reaches the translate stage as an entry.
func stageType(gold string) string {
	switch gold {
	case "page-number":
		return model.RegionTypePageNumber
	case "separator", "header", "footnote":
		return gold
	default: // body, matn, heading
		return model.RegionTypeEntry
	}
}

func regionPage(final, page string) (*model.RegionPage, map[string]string, error) {
	data, err := os.ReadFile(filepath.Join(final, page+".json")) //nolint:gosec // G304: gold-set path given on the command line
	if err != nil {
		return nil, nil, err
	}
	var g goldPage
	if err := json.Unmarshal(data, &g); err != nil {
		return nil, nil, err
	}
	sort.SliceStable(g.Regions, func(i, j int) bool { return g.Regions[i].Order < g.Regions[j].Order })
	rp := &model.RegionPage{Version: "2.0", PageNumber: g.Source.Page}
	goldTypes := make(map[string]string, len(g.Regions))
	for _, r := range g.Regions {
		rp.Regions = append(rp.Regions, model.Region{ID: r.ID, BBox: model.BBox(r.Box), Text: r.Text, Type: stageType(r.Type)})
		rp.ReadingOrder = append(rp.ReadingOrder, r.ID)
		goldTypes[r.ID] = r.Type
	}
	return rp, goldTypes, nil
}

// pageResult is OUT/<page>.json.
type pageResult struct {
	Page            string                      `json:"page"`
	Model           string                      `json:"model"`
	GoldTypes       map[string]string           `json:"gold_types"`
	GlossaryContext []string                    `json:"glossary_context"`
	SystemPrompt    string                      `json:"system_prompt"`
	UserPrompt      string                      `json:"user_prompt"`
	WallSeconds     float64                     `json:"wall_seconds"`
	Retries         []string                    `json:"retries,omitempty"`
	LoadAvg         [2]string                   `json:"load_avg"` // vm.loadavg before and after: the Mac is shared
	Metrics         *chatMetrics                `json:"metrics"`
	Raw             string                      `json:"raw"`
	Thinking        string                      `json:"thinking,omitempty"`
	Error           string                      `json:"error,omitempty"`
	Translated      *model.TranslatedRegionPage `json:"translated"`
}

func translatePage(ctx context.Context, rec *recorder, slv *solver.Solver, tr *translation.Translator, final, out, page string) error {
	rp, goldTypes, err := regionPage(final, page)
	if err != nil {
		return err
	}
	// No previous page: the gold pages are not consecutive, so the stage's
	// context window (previous headers and summary) is empty for each.
	solved := slv.SolvePage(rp, nil, "")
	rec.reset()
	loadBefore := loadAvg()
	started := time.Now()
	translated, err := tr.TranslatePage(ctx, solved, nil, rec.model)
	res := pageResult{
		Page: page, Model: rec.model, GoldTypes: goldTypes, GlossaryContext: solved.GlossaryContext,
		SystemPrompt: rec.lastSystem, UserPrompt: rec.lastUser, WallSeconds: time.Since(started).Seconds(),
		LoadAvg: [2]string{loadBefore, loadAvg()}, Retries: rec.retries,
		Metrics: rec.last, Raw: rec.lastRaw, Thinking: rec.lastThinking, Translated: translated,
	}
	if err != nil {
		if ctx.Err() != nil {
			return err // interrupted: nothing to record
		}
		// Recorded, not fatal: ollama refused the answer (a 500 such as
		// "token repeat limit reached"), or the model answered and the stage
		// could not use it. Either way the stage would have no page.
		res.Error = err.Error()
	}
	fmt.Printf("%s %s %.0fs %s\n", rec.model, page, res.WallSeconds, res.Error)
	return writeJSON(filepath.Join(out, page+".json"), res)
}

func writeJSON(path string, v any) error {
	data, err := json.MarshalIndent(v, "", " ")
	if err != nil {
		return err
	}
	tmp := path + ".tmp"
	if err := os.WriteFile(tmp, data, 0o600); err != nil {
		return err
	}
	return os.Rename(tmp, path)
}

// clientConfig is the stage's client for a local provider: the translate
// stage's retry defaults (translate.retry: 3 attempts, 2 s backoff; a 500
// such as ollama's "token repeat limit reached" is retried) and its rate for
// a local provider (defaultRPM). Retries are counted per page, and a page's
// time includes them, as it would in production.
func clientConfig() apiclient.ClientConfig {
	return apiclient.ClientConfig{Timeout: requestTimeout, MaxRetries: 3, BaseBackoff: 2 * time.Second, RequestsPerMinute: 1000}
}
