package main

import (
	"context"
	"errors"
	"fmt"
	"log/slog"
	"os"
	"os/exec"
	"strconv"
	"strings"
	"sync"
	"time"

	"github.com/mmdemirbas/mutercim/internal/apiclient"
)

// sampleEvery is how often the memory sampler reads ollama's state.
const sampleEvery = 2 * time.Second

// The request body is provider.OllamaProvider's plus options.num_ctx and
// keep_alive (see main.go): no think flag, no format, no sampling options.
// The response adds the counts and durations ollama sends with every
// non-streamed answer.
type chatRequest struct {
	Model     string        `json:"model"`
	Messages  []chatMessage `json:"messages"`
	Stream    bool          `json:"stream"`
	Options   chatOptions   `json:"options"`
	KeepAlive string        `json:"keep_alive"`
}

type chatOptions struct {
	NumCtx int `json:"num_ctx"`
}

type chatMessage struct {
	Role     string `json:"role"`
	Content  string `json:"content"`
	Thinking string `json:"thinking,omitempty"`
}

// chatMetrics are ollama's numbers for one answer; durations in nanoseconds.
type chatMetrics struct {
	DoneReason         string `json:"done_reason"`
	TotalDuration      int64  `json:"total_duration"`
	LoadDuration       int64  `json:"load_duration"`
	PromptEvalCount    int    `json:"prompt_eval_count"`
	PromptEvalDuration int64  `json:"prompt_eval_duration"`
	EvalCount          int    `json:"eval_count"`
	EvalDuration       int64  `json:"eval_duration"`
}

type chatResponse struct {
	Message chatMessage `json:"message"`
	chatMetrics
}

// recorder is a provider.Provider for the translate stage that remembers
// the last exchange.
type recorder struct {
	client    *apiclient.Client // the translate request's, with the stage's retries
	aux       *apiclient.Client // load, show, ps, unload: no retries, no OnRetry
	model     string
	baseURL   string
	numCtx    int
	keepAlive string

	lastSystem, lastUser, lastRaw, lastThinking string
	last                                        *chatMetrics
	retries                                     []string
}

func newRecorder(modelName string, numCtx int, keepAlive string, logger *slog.Logger) *recorder {
	host := os.Getenv("OLLAMA_HOST") // as provider.NewOllamaProvider
	if host == "" {
		host = "http://localhost:11434"
	}
	aux := clientConfig()
	aux.MaxRetries = 0
	r := &recorder{client: apiclient.NewClient(clientConfig(), logger), aux: apiclient.NewClient(aux, logger),
		model: modelName, baseURL: host, numCtx: numCtx, keepAlive: keepAlive}
	r.client.OnRetry = func(attempt, _, status int, _ time.Duration) {
		r.retries = append(r.retries, fmt.Sprintf("attempt %d: HTTP %d", attempt+1, status))
	}
	return r
}

func (r *recorder) Name() string         { return "ollama" }
func (r *recorder) SupportsVision() bool { return false }

func (r *recorder) ReadFromImage(context.Context, []byte, string, string) (string, error) {
	return "", errors.New("the harness only translates")
}

func (r *recorder) Translate(ctx context.Context, systemPrompt, userPrompt string) (string, error) {
	r.lastSystem, r.lastUser = systemPrompt, userPrompt
	resp, err := apiclient.DoJSON[chatResponse](r.client, ctx, apiclient.Request{
		Method:  "POST",
		URL:     r.baseURL + "/api/chat",
		Headers: map[string]string{"Content-Type": "application/json"},
		Body: chatRequest{Model: r.model, Stream: false, Options: chatOptions{NumCtx: r.numCtx}, KeepAlive: r.keepAlive, Messages: []chatMessage{
			{Role: "system", Content: systemPrompt},
			{Role: "user", Content: userPrompt},
		}},
	})
	if err != nil {
		return "", fmt.Errorf("ollama translate: %w", err)
	}
	m := resp.chatMetrics
	r.last, r.lastRaw, r.lastThinking = &m, resp.Message.Content, resp.Message.Thinking
	return resp.Message.Content, nil
}

func (r *recorder) reset() {
	r.lastSystem, r.lastUser, r.lastRaw, r.lastThinking, r.last, r.retries = "", "", "", "", nil, nil
}

// runInfo is OUT/run.json.
type runInfo struct {
	Model         string         `json:"model"`
	Digest        string         `json:"digest"`
	SizeBytes     int64          `json:"size_bytes"`
	Details       map[string]any `json:"details"`
	Capabilities  []string       `json:"capabilities"`
	Parameters    string         `json:"parameters"`
	OllamaVersion string         `json:"ollama_version"`
	LoadWallSecs  float64        `json:"load_wall_seconds"`
	LoadDuration  int64          `json:"load_duration_ns"`
	ContextLength int            `json:"context_length"`
	NumCtx        int            `json:"num_ctx_requested"`
	KeepAlive     string         `json:"keep_alive"`
	PeakSize      int64          `json:"peak_ps_size_bytes"`
	PeakSizeVRAM  int64          `json:"peak_ps_size_vram_bytes"`
	PeakRunnerRSS int64          `json:"peak_runner_rss_bytes"`
	PagesSeconds  float64        `json:"pages_seconds"`
	Pages         []string       `json:"pages"`
	At            string         `json:"at"`
}

type tagsResponse struct {
	Models []struct {
		Name    string         `json:"name"`
		Digest  string         `json:"digest"`
		Size    int64          `json:"size"`
		Details map[string]any `json:"details"`
	} `json:"models"`
}

type showResponse struct {
	Capabilities []string `json:"capabilities"`
	Parameters   string   `json:"parameters"`
}

type psResponse struct {
	Models []struct {
		Name          string `json:"name"`
		Size          int64  `json:"size"`
		SizeVRAM      int64  `json:"size_vram"`
		ContextLength int    `json:"context_length"`
	} `json:"models"`
}

func (r *recorder) req(method, path string, body any) apiclient.Request {
	return apiclient.Request{Method: method, URL: r.baseURL + path, Headers: map[string]string{"Content-Type": "application/json"}, Body: body}
}

// load describes the model and loads it with an empty generate request, the
// way ollama preloads, so the first page's time is not the load's.
func (r *recorder) load(ctx context.Context) (runInfo, error) {
	info := runInfo{Model: r.model, NumCtx: r.numCtx, KeepAlive: r.keepAlive, At: time.Now().UTC().Format(time.RFC3339)}
	tags, err := apiclient.DoJSON[tagsResponse](r.aux, ctx, r.req("GET", "/api/tags", nil))
	if err != nil {
		return info, err
	}
	for _, m := range tags.Models {
		if m.Name == r.model {
			info.Digest, info.SizeBytes, info.Details = m.Digest, m.Size, m.Details
		}
	}
	if info.Digest == "" {
		return info, fmt.Errorf("model %s is not pulled", r.model)
	}
	show, err := apiclient.DoJSON[showResponse](r.aux, ctx, r.req("POST", "/api/show", map[string]string{"model": r.model}))
	if err != nil {
		return info, err
	}
	info.Capabilities, info.Parameters = show.Capabilities, show.Parameters
	if v, err := apiclient.DoJSON[map[string]string](r.aux, ctx, r.req("GET", "/api/version", nil)); err == nil {
		info.OllamaVersion = v["version"]
	}
	started := time.Now()
	gen, err := apiclient.DoJSON[chatMetrics](r.aux, ctx, r.req("POST", "/api/generate", map[string]any{
		"model": r.model, "options": chatOptions{NumCtx: r.numCtx}, "keep_alive": r.keepAlive,
	}))
	if err != nil {
		return info, fmt.Errorf("load %s: %w", r.model, err)
	}
	info.LoadWallSecs, info.LoadDuration = time.Since(started).Seconds(), gen.LoadDuration
	return info, nil
}

// unload asks ollama to drop the model now (keep_alive 0, as `ollama stop`).
func (r *recorder) unload() error {
	ctx, cancel := context.WithTimeout(context.Background(), time.Minute)
	defer cancel()
	_, err := r.aux.Do(ctx, r.req("POST", "/api/generate", map[string]any{"model": r.model, "keep_alive": 0}))
	return err
}

// sampleMemory records the peak of ollama's own accounting for the loaded
// model (/api/ps) and of the runner processes' resident memory until the
// returned stop function is called.
func (r *recorder) sampleMemory(ctx context.Context, info *runInfo) (stop func()) {
	ctx, cancel := context.WithCancel(ctx)
	var wg sync.WaitGroup
	var mu sync.Mutex
	sample := func() {
		ps, err := apiclient.DoJSON[psResponse](r.aux, ctx, r.req("GET", "/api/ps", nil))
		rss := runnerRSS()
		mu.Lock()
		defer mu.Unlock()
		info.PeakRunnerRSS = max(info.PeakRunnerRSS, rss)
		if err != nil {
			return
		}
		for _, m := range ps.Models {
			if m.Name == r.model {
				info.PeakSize = max(info.PeakSize, m.Size)
				info.PeakSizeVRAM = max(info.PeakSizeVRAM, m.SizeVRAM)
				info.ContextLength = m.ContextLength
			}
		}
	}
	wg.Add(1)
	go func() {
		defer wg.Done()
		t := time.NewTicker(sampleEvery)
		defer t.Stop()
		for {
			sample()
			select {
			case <-ctx.Done():
				return
			case <-t.C:
			}
		}
	}()
	return func() { cancel(); wg.Wait() }
}

// runnerRSS sums the resident memory of ollama's runner processes: ollama
// 0.40 starts llama.cpp's llama-server for a GGUF model and `ollama runner`
// for its own engine. /api/ps size is ollama's own estimate, which for a
// llama-server runner leaves out most of the KV cache.
func runnerRSS() int64 {
	out, err := exec.Command("ps", "-axo", "rss=,command=").Output()
	if err != nil {
		return 0
	}
	var total int64
	for _, line := range strings.Split(string(out), "\n") {
		fields := strings.Fields(line)
		if len(fields) < 2 {
			continue
		}
		isRunner := strings.HasSuffix(fields[1], "/llama-server") ||
			(strings.HasSuffix(fields[1], "/ollama") && len(fields) > 2 && fields[2] == "runner")
		if !isRunner {
			continue
		}
		if kb, err := strconv.ParseInt(fields[0], 10, 64); err == nil {
			total += kb * 1024
		}
	}
	return total
}

// loadAvg is the system's 1, 5 and 15 minute load average.
func loadAvg() string {
	out, err := exec.Command("sysctl", "-n", "vm.loadavg").Output()
	if err != nil {
		return ""
	}
	return strings.Trim(strings.TrimSpace(string(out)), "{} ")
}
