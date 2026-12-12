package cli

import (
	"context"
	"fmt"
	"log/slog"
	"time"

	"github.com/mmdemirbas/mutercim/internal/config"
	"github.com/mmdemirbas/mutercim/internal/display"
	"github.com/mmdemirbas/mutercim/internal/model"
	"github.com/mmdemirbas/mutercim/internal/ocr"
	"github.com/mmdemirbas/mutercim/internal/pipeline"
	"github.com/mmdemirbas/mutercim/internal/workspace"
	"github.com/spf13/cobra"
)

//nolint:cyclop,gocognit // cobra command with pipeline dispatch and flag wiring
func newOCRCmd() *cobra.Command {
	cmd := &cobra.Command{
		Use:   "ocr",
		Short: "(Phase 3) Extract text from page images using OCR",
		Long:  "Runs OCR on page images using layout regions if available. The paddleocr-vl tool runs natively on the host through uv.",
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

			if cfg.OCR.Tool == "" {
				fmt.Println("OCR is disabled (ocr.tool not configured). The read phase will use vision LLM for text extraction.")
				return nil
			}

			// Determine page range: CLI flag > all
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
				if err := runPrerequisites(cmd.Context(), phaseOCR, ws, cfg, pagesToProcess, display.FromContext(cmd.Context())); err != nil {
					return err
				}
			}

			logger := slog.Default()

			// Create OCR tool
			tool := ocr.NewTool(cfg.OCR.Tool)
			if tool == nil {
				return fmt.Errorf("unknown OCR tool: %q", cfg.OCR.Tool)
			}
			defer stopOCRTool(tool, logger)
			_, err = pipeline.OCR(cmd.Context(), pipeline.OCROptions{
				Workspace: ws,
				Config:    cfg,
				Tool:      tool,
				Pages:     pagesToProcess,
				Force:     force,
				Logger:    logger,
				Display:   display.FromContext(cmd.Context()),
			})
			return err
		},
	}

	return cmd
}

// ocrStopTimeout bounds how long stopping the OCR tool may take when a run
// ends; the tool's own stop escalates to SIGKILL well before it.
const ocrStopTimeout = 30 * time.Second

// stopOCRTool stops an OCR tool when a run ends, however it ends: success,
// error or a cancelled context (Ctrl-C). A native tool runs its model server
// in a process group of its own, which outlives mutercim unless stopped here.
// It uses a fresh context so a cancelled run still waits for the server to
// exit.
func stopOCRTool(tool ocr.Tool, logger *slog.Logger) {
	ctx, cancel := context.WithTimeout(context.Background(), ocrStopTimeout)
	defer cancel()
	if err := tool.Stop(ctx); err != nil {
		logger.Warn("failed to stop ocr tool", "tool", tool.Name(), "error", err)
	}
}
