# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = [
#   "torch==2.15.0",
#   "torchvision==0.29.2",
#   "transformers==5.25.0",
#   "pillow==13.0.0",
# ]
# ///
"""PaddleOCR-VL-1.8 (0.9B) reading the gold set's region crops, on Apple silicon.

    ~/dev/mmdemirbas/ajans/scripts/heavy-run --weight 4 --label "altin: paddleocr-vl" -- \
        uv run eval/altin/readers/paddleocr_vl.py arsiv/altin-set arsiv/altin-set/readers/paddleocr-vl-1.8

Route: the model card's "usage with Transformers" (element-level OCR, task
prompt "OCR:", max_pixels 1280*28*28, the tested Transformers 5.25.0), on the
MPS device instead of CUDA. Float32 as the card picks for non-CUDA devices.
Greedy decoding; max_new_tokens raised from the card's 512 to 4096 because a
full-page body region is longer than 512 tokens.
"""

from __future__ import annotations

import sys
from pathlib import Path

import torch
import transformers
from PIL import Image
from transformers import AutoModelForImageTextToText, AutoProcessor

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import parse_args, read_pages  # noqa: E402

MODEL = "PaddlePaddle/PaddleOCR-VL-1.8"
REVISION = "104b2c073daf3dd0fa96d2f1eca46c5002f0e6f5"
MAX_PIXELS = 1280 * 28 * 28
MAX_NEW_TOKENS = 4096


def main() -> int:
    a = parse_args(__doc__)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model = AutoModelForImageTextToText.from_pretrained(MODEL, revision=REVISION, dtype=torch.float32).to(device).eval()
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION)
    eos = processor.tokenizer.eos_token_id

    def read(image: Image.Image) -> tuple[str, dict]:
        messages = [{"role": "user", "content": [{"type": "image", "image": image}, {"type": "text", "text": "OCR:"}]}]
        inputs = processor.apply_chat_template(
            messages, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt",
            processor_kwargs={"images_kwargs": {"size": {
                "shortest_edge": processor.image_processor.size["shortest_edge"], "longest_edge": MAX_PIXELS}}},
        ).to(model.device)
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False)
        ids = out[0, inputs["input_ids"].shape[-1]:].tolist()
        hit_cap = ids[-1:] != [eos]
        if not hit_cap:
            ids.pop()
        grid = inputs.get("image_grid_thw")
        return processor.decode(ids, skip_special_tokens=True), {
            "new_tokens": len(ids), "hit_token_cap": hit_cap,
            "grid_thw": grid[0].tolist() if grid is not None else None}

    read_pages(a, read, {"model": MODEL, "revision": REVISION, "device": device, "dtype": "float32",
                         "prompt": "OCR:", "max_pixels": MAX_PIXELS, "max_new_tokens": MAX_NEW_TOKENS,
                         "torch": torch.__version__, "transformers": transformers.__version__})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
