package cli

import (
	"fmt"
	"log/slog"
	"os"
	"strings"
	"time"

	"github.com/mmdemirbas/mutercim/internal/apiclient"
	"github.com/mmdemirbas/mutercim/internal/config"
	"github.com/mmdemirbas/mutercim/internal/display"
	"github.com/mmdemirbas/mutercim/internal/model"
	"github.com/mmdemirbas/mutercim/internal/pipeline"
	"github.com/mmdemirbas/mutercim/internal/provider"
	"github.com/mmdemirbas/mutercim/internal/workspace"
	"github.com/spf13/cobra"
)

//nolint:cyclop,gocognit,funlen // cobra command with pipeline dispatch and flag wiring
func newReadCmd() *cobra.Command {
	var (
		readProvider string
		readModel    string
		concurrency  int
	)

	cmd := &cobra.Command{
		Use:   "read",
		Short: "(Phase 4) Read structured data from page images or OCR output",
		Long:  "Sends page images (or OCR text when OCR is enabled) to an AI model and reads structured JSON with regions and metadata. When OCR is enabled, text-only LLMs can be used instead of vision models.",
		RunE: func(cmd *cobra.Command, args []string) error {
			ws, err := workspace.Discover(".")
			if err != nil {
				return fmt.Errorf("workspace: %w", err)
			}

			configPath := cfgFile
			if configPath == "" {
				configPath = ws.ConfigPath()
			}
			cfg, err := config.Load(configPath)
			if err != nil {
				return fmt.Errorf("config: %w", err)
			}
			applyOutputDir(ws, cfg)

			// Apply CLI flag overrides — override the models list
			if readProvider != "" || readModel != "" {
				p := readProvider
				if p == "" && len(cfg.Read.Models) > 0 {
					p = cfg.Read.Models[0].Provider
				}
				m := readModel
				if m == "" && len(cfg.Read.Models) > 0 {
					m = cfg.Read.Models[0].Model
				}
				cfg.Read.Models = []config.ModelSpec{{Provider: p, Model: m}}
			}
			if concurrency > 0 {
				cfg.Read.Concurrency = concurrency
			}

			logger := slog.Default()

			chain, err := createProviderChain(cfg.Read.Models, cfg.Read.Retry, cfg.AllowCloud, logger)
			if err != nil {
				return err
			}
			defer chain.Close()

			// Determine page range from --pages CLI flag
			pageSpec := pages

			var pagesToProcess []int
			if pageSpec != "" && pageSpec != "all" {
				ranges, err := model.ParsePageRanges(pageSpec)
				if err != nil {
					return fmt.Errorf("parse pages %q: %w", pageSpec, err)
				}
				pagesToProcess, err = model.ExpandPages(ranges)
				if err != nil {
					return fmt.Errorf("expand pages: %w", err)
				}
			}

			// Auto-run prerequisites if needed
			if auto {
				if err := runPrerequisites(cmd.Context(), phaseRead, ws, cfg, pagesToProcess, display.FromContext(cmd.Context())); err != nil {
					return err
				}
			}

			// Run read pipeline
			_, err = pipeline.Read(cmd.Context(), pipeline.ReadOptions{
				Workspace: ws,
				Config:    cfg,
				Provider:  chain,
				Pages:     pagesToProcess,
				Force:     force,
				Logger:    logger,
				Display:   display.FromContext(cmd.Context()),
			})
			return err
		},
	}

	cmd.Flags().StringVarP(&readProvider, "provider", "P", "", "AI provider: gemini, claude, openai, groq, mistral, openrouter, xai, ollama (default: from config)")
	cmd.Flags().StringVarP(&readModel, "model", "m", "", "AI model name (default: from config)")
	cmd.Flags().IntVarP(&concurrency, "concurrency", "n", 0, "parallel read workers (default: from config)")

	return cmd
}

// resolveAPIKey returns the API key for the given provider from environment variables.
func resolveAPIKey(providerName string) (string, error) {
	envVar := apiKeyEnvVar(providerName)
	if envVar == "" {
		return "", nil // Local providers (ollama, surya) don't need a key
	}

	key := os.Getenv(envVar)
	if key == "" {
		return "", fmt.Errorf("%s environment variable is not set (required for %s provider)", envVar, providerName)
	}
	return key, nil
}

// apiKeyEnvVar returns the environment variable name for a provider's API key.
// Returns empty string for providers that don't need a key.
func apiKeyEnvVar(providerName string) string {
	switch providerName {
	case "gemini":
		return "GEMINI_API_KEY"
	case "claude":
		return "ANTHROPIC_API_KEY"
	case "openai":
		return "OPENAI_API_KEY"
	case "groq":
		return "GROQ_API_KEY"
	case "mistral":
		return "MISTRAL_API_KEY"
	case "openrouter":
		return "OPENROUTER_API_KEY"
	case "xai":
		return "XAI_API_KEY"
	case "ollama", "surya", "llamacpp", "mlx":
		// Local providers don't authenticate. llama-server and
		// mlx_lm.server accept any Bearer token (or none).
		return ""
	default:
		return strings.ToUpper(providerName) + "_API_KEY"
	}
}

// clientTimeout returns an appropriate HTTP timeout for the given provider.
func clientTimeout(providerName string) time.Duration {
	switch providerName {
	case "ollama", "llamacpp", "mlx":
		// Local inference is bandwidth-unbounded but CPU/GPU-bound; long
		// generations on a small machine take minutes for a few k tokens.
		return 10 * time.Minute
	default:
		return 120 * time.Second
	}
}

// defaultRPM returns the default rate limit for a provider.
func defaultRPM(providerName string) int {
	switch providerName {
	case "gemini":
		return 10
	case "claude":
		return 50
	case "openai":
		return 500
	case "groq":
		return 30
	case "mistral":
		return 60
	case "openrouter":
		return 200
	case "xai":
		return 60
	case "ollama", "llamacpp", "mlx":
		return 1000 // local, effectively unlimited
	default:
		return 14
	}
}

// detectVision determines whether a model supports vision input.
// Provider-native APIs (gemini, claude, ollama) always support vision.
// For OpenAI-compatible providers, we check the model name for known
// vision-capable patterns. Users can always override via the `vision` field.
func detectVision(providerName, modelName string) bool {
	// Native providers always support vision
	switch providerName {
	case "gemini", "claude", "openai":
		return true
	case "ollama":
		return true
	}

	// OpenAI-compatible providers: check model name for vision patterns
	lower := strings.ToLower(modelName)
	visionPatterns := []string{
		"vision", "vl", "scout", "pixtral",
		"gemma-3", "gemma3",
		"gpt-4o", "gpt-4-turbo",
		"llava", "bakllava",
	}
	for _, pattern := range visionPatterns {
		if strings.Contains(lower, pattern) {
			return true
		}
	}

	return false
}

// createProviderChain builds a failover chain from a list of model specs.
// Each model gets its own apiclient.Client with its own rate limiter.
//
// When allowCloud is false, providers of class cloud are filtered out
// before any API key lookup or client creation. Unknown-class providers
// are also filtered (treat-as-cloud under default-deny). Local providers
// always run.
func createProviderChain(models []config.ModelSpec, retryCfg config.RetryConfig, allowCloud bool, logger *slog.Logger) (*provider.FailoverChain, error) {
	var providers []provider.Provider
	var clients []*apiclient.Client

	cleanup := func() {
		for _, c := range clients {
			c.Close()
		}
	}

	var labels []string
	cloudFiltered := 0

	for _, spec := range models {
		class := provider.ClassFor(spec.Provider)
		if !allowCloud && class != provider.ClassLocal {
			logger.Warn("skipping cloud model (allow_cloud=false)", "provider", spec.Provider, "model", spec.Model, "class", string(class))
			fmt.Fprintf(os.Stderr, "warning: skipping %s/%s — cloud provider blocked by allow_cloud=false\n", spec.Provider, spec.Model)
			cloudFiltered++
			continue
		}

		apiKey, err := resolveAPIKey(spec.Provider)
		if err != nil {
			logger.Warn("skipping model (API key not set)", "provider", spec.Provider, "model", spec.Model, "error", err)
			fmt.Fprintf(os.Stderr, "warning: skipping %s/%s — %v\n", spec.Provider, spec.Model, err)
			continue
		}

		client := newProviderClient(spec, retryCfg, logger)
		clients = append(clients, client)

		p, err := buildSingleProvider(spec, client, apiKey)
		if err != nil {
			cleanup()
			return nil, err
		}
		providers = append(providers, p)
		labels = append(labels, spec.Provider+"/"+spec.Model)
	}

	if len(providers) == 0 {
		cleanup()
		if cloudFiltered > 0 && !allowCloud {
			return nil, fmt.Errorf("no usable providers: all %d configured models are cloud-class and allow_cloud=false; set allow_cloud: true in mutercim.yaml to opt in, or add a local provider (e.g. ollama)", cloudFiltered)
		}
		return nil, fmt.Errorf("no usable providers: set API keys for at least one configured model (e.g. GEMINI_API_KEY)")
	}

	return provider.NewFailoverChain(providers, clients, 60*time.Second, logger, labels...), nil
}

// newProviderClient creates the HTTP client for one ModelSpec.
func newProviderClient(spec config.ModelSpec, retryCfg config.RetryConfig, logger *slog.Logger) *apiclient.Client {
	rpm := spec.RPM
	if rpm == 0 {
		rpm = defaultRPM(spec.Provider)
	}
	return apiclient.NewClient(apiclient.ClientConfig{
		Timeout:           clientTimeout(spec.Provider),
		MaxRetries:        retryCfg.MaxAttempts,
		BaseBackoff:       time.Duration(retryCfg.BackoffSeconds) * time.Second,
		RequestsPerMinute: rpm,
	}, logger)
}

// buildSingleProvider creates one provider from a ModelSpec.
func buildSingleProvider(spec config.ModelSpec, client *apiclient.Client, apiKey string) (provider.Provider, error) {
	vision := detectVision(spec.Provider, spec.Model)
	if spec.Vision != nil {
		vision = *spec.Vision
	}

	switch spec.Provider {
	case "gemini":
		return provider.NewGeminiProvider(client, apiKey, spec.Model), nil
	case "claude":
		return provider.NewClaudeProvider(client, apiKey, spec.Model), nil
	case "ollama":
		return provider.NewOllamaProvider(client, spec.Model), nil
	case "surya":
		return nil, fmt.Errorf("surya provider is not yet implemented")
	default:
		// OpenAI-compatible providers
		baseURL := spec.BaseURL
		if baseURL == "" {
			if preset, ok := provider.OpenAICompatPresets[spec.Provider]; ok {
				baseURL = preset
			} else {
				return nil, fmt.Errorf("unknown provider %q (no base_url configured)", spec.Provider)
			}
		}
		return provider.NewOpenAICompatProvider(client, spec.Provider, apiKey, spec.Model, baseURL, vision), nil
	}
}
