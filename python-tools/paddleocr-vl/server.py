"""PaddleOCR-VL-1.8 HTTP server for mutercim's ocr stage.

mutercim's Go side (internal/ocr/paddleocr_vl.go) starts this file through
`uv run` with PORT set, waits for GET /health to say "ready", and posts page
images to it. The model is loaded once, in the background, so /health answers
while it loads.

The reading is the one the December 2026 reading race measured
(eval/altin/readers/paddleocr_vl.py): the model card's element-level route,
task prompt "OCR:", float32, greedy decoding, max_pixels 1280*28*28, on MPS
when the machine has it. Each layout region is cropped at its exact box (no
padding, as eval/altin/crop.py cut the race's crops) and read on its own.

Endpoints:
  GET  /health        {"status": "ready"|"loading"|"failed", "model": ...}
  POST /ocr           multipart image -> {"text", "model", "elapsed_ms", "hit_token_cap"}
  POST /ocr/regions   multipart image + regions JSON [{"id", "bbox": [x1,y1,x2,y2]}]
                      -> {"results": [{"id", "text", "elapsed_ms", "hit_token_cap"}],
                          "model", "total_elapsed_ms"}

Post-processing (rule lines, LaTeX page numbers, the honorific check) is the
Go side's: internal/ocr/postprocess.go.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from collections.abc import Callable

from flask import Flask, jsonify, request
from PIL import Image

MODEL = "PaddlePaddle/PaddleOCR-VL-1.8"
REVISION = "104b2c073daf3dd0fa96d2f1eca46c5002f0e6f5"
PROMPT = "OCR:"
MAX_PIXELS = 1280 * 28 * 28
#: The card's 512 is too short for a full-page body region.
MAX_NEW_TOKENS = 4096

logger = logging.getLogger("paddleocr-vl")

#: A reader: image -> (text, hit_token_cap).
ReadFn = Callable[[Image.Image], tuple[str, bool]]


class Model:
    """The model, loaded once. `read` is set when loading has finished."""

    def __init__(self) -> None:
        self.read: ReadFn | None = None
        self.error: str | None = None
        self.label = f"{MODEL}@{REVISION[:8]}"

    def load(self) -> None:
        try:
            self.read = load_reader()
        except Exception as exc:  # noqa: BLE001 - reported through /health
            logger.exception("model load failed")
            self.error = f"{type(exc).__name__}: {exc}"


def load_reader() -> ReadFn:
    """Load PaddleOCR-VL-1.8 and return a function that reads one image."""
    import torch  # heavy: imported here so the HTTP layer loads without it
    from transformers import AutoModelForImageTextToText, AutoProcessor

    device = "mps" if torch.backends.mps.is_available() else "cpu"
    logger.info("loading %s@%s on %s (float32)", MODEL, REVISION[:8], device)
    t0 = time.monotonic()
    model = AutoModelForImageTextToText.from_pretrained(
        MODEL, revision=REVISION, dtype=torch.float32).to(device).eval()
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION)
    eos = processor.tokenizer.eos_token_id
    size = {"shortest_edge": processor.image_processor.size["shortest_edge"], "longest_edge": MAX_PIXELS}
    logger.info("model loaded in %.1fs", time.monotonic() - t0)

    def read(image: Image.Image) -> tuple[str, bool]:
        messages = [{"role": "user", "content": [{"type": "image", "image": image},
                                                 {"type": "text", "text": PROMPT}]}]
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            processor_kwargs={"images_kwargs": {"size": size}},
        ).to(model.device)
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False)
        ids = out[0, inputs["input_ids"].shape[-1]:].tolist()
        hit_cap = ids[-1:] != [eos]
        if not hit_cap:
            ids.pop()
        return processor.decode(ids, skip_special_tokens=True).strip(), hit_cap

    return read


def crop_region(image: Image.Image, bbox: list[int]) -> Image.Image:
    """Crop [x1, y1, x2, y2] clamped to the image; ValueError when nothing is left."""
    if len(bbox) != 4:
        raise ValueError(f"bbox needs 4 numbers, got {bbox!r}")
    x1, y1 = max(0, int(bbox[0])), max(0, int(bbox[1]))
    x2, y2 = min(image.width, int(bbox[2])), min(image.height, int(bbox[3]))
    if x2 <= x1 or y2 <= y1:
        raise ValueError(f"bbox {bbox!r} is empty inside a {image.width}x{image.height} image")
    return image.crop((x1, y1, x2, y2))


def timed_read(read: ReadFn, image: Image.Image) -> tuple[str, bool, int]:
    t0 = time.monotonic()
    text, hit_cap = read(image)
    return text, hit_cap, int((time.monotonic() - t0) * 1000)


def create_app(model: Model) -> Flask:
    app = Flask(__name__)

    def not_ready():
        if model.error:
            return jsonify({"error": f"model failed to load: {model.error}"}), 500
        return jsonify({"error": "model not loaded"}), 503

    @app.get("/health")
    def health():
        if model.read is not None:
            return jsonify({"status": "ready", "model": model.label})
        if model.error:
            return jsonify({"status": "failed", "model": model.label, "error": model.error}), 500
        return jsonify({"status": "loading", "model": model.label}), 503

    @app.post("/ocr")
    def ocr_page():
        if model.read is None:
            return not_ready()
        file = request.files.get("image")
        if file is None:
            return jsonify({"error": "no image provided"}), 400
        image = Image.open(file.stream).convert("RGB")
        text, hit_cap, ms = timed_read(model.read, image)
        logger.info("page: %dms, %d chars%s", ms, len(text), ", hit token cap" if hit_cap else "")
        return jsonify({"text": text, "model": model.label, "elapsed_ms": ms, "hit_token_cap": hit_cap})

    @app.post("/ocr/regions")
    def ocr_regions():
        if model.read is None:
            return not_ready()
        file = request.files.get("image")
        regions_json = request.form.get("regions")
        if file is None or not regions_json:
            return jsonify({"error": "image and regions required"}), 400
        try:
            regions = json.loads(regions_json)
            image = Image.open(file.stream).convert("RGB")
            crops = [(r["id"], crop_region(image, r["bbox"])) for r in regions]
        except (ValueError, KeyError, TypeError) as exc:
            return jsonify({"error": f"bad regions: {exc}"}), 400
        results, t0 = [], time.monotonic()
        for rid, crop in crops:
            text, hit_cap, ms = timed_read(model.read, crop)
            results.append({"id": rid, "text": text, "elapsed_ms": ms, "hit_token_cap": hit_cap})
            logger.info("region %s: %dms, %d chars%s", rid, ms, len(text), ", hit token cap" if hit_cap else "")
        return jsonify({"results": results, "model": model.label,
                        "total_elapsed_ms": int((time.monotonic() - t0) * 1000)})

    return app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    model = Model()
    threading.Thread(target=model.load, daemon=True).start()
    port = int(os.environ.get("PORT", "8000"))
    # Loopback only: the API has no authentication. mutercim reaches it from
    # the same machine; nothing else is meant to connect.
    host = "127.0.0.1"
    logger.info("starting server on %s:%d", host, port)
    # threaded=False: one request at a time; the model is not shared safely.
    create_app(model).run(host=host, port=port, threaded=False)


if __name__ == "__main__":
    main()
