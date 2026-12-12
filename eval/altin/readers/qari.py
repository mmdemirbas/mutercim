# /// script
# requires-python = ">=3.11,<3.14"
# dependencies = [
#   "torch==2.15.0",
#   "torchvision==0.29.2",
#   "transformers==4.57.6",
#   "accelerate==1.16.0",
#   "qwen-vl-utils==0.0.14",
#   "pillow==13.0.0",
# ]
# ///
"""Qari-OCR v0.3 (the model mutercim's `ocr` stage uses) reading the gold set's region crops.

    ~/dev/mmdemirbas/ajans/scripts/heavy-run --weight 4 --label "altin: qari" -- \
        uv run eval/altin/readers/qari.py arsiv/altin-set arsiv/altin-set/readers/qari-v0.3

As python-tools/qari-ocr/server.py runs it: the same model, prompt, dtype
("auto": the checkpoint's bfloat16) and max_new_tokens (2000), transformers
inside that project's range (>=4.45,<5). Greedy decoding (the checkpoint's
generation_config). Two settings differ, both stated in the meta files:
  - device MPS (the server's default is CPU);
  - max_pixels 2560*28*28 (about 2.0 Mpx) instead of the checkpoint's 12.8 Mpx.
    A Riyaz crop at 632 ppi is up to 9.6 Mpx, about 49k vision patches under
    full attention, which does not fit; the cap brings it to about 290 ppi,
    near the 300 dpi pages mutercim's pipeline feeds Qari, and leaves the
    300 dpi Anfas crops (at most 2.2 Mpx) almost untouched.
"""

from __future__ import annotations

import sys
from pathlib import Path

import torch
import transformers
from PIL import Image
from qwen_vl_utils import process_vision_info
from transformers import AutoProcessor, Qwen2VLForConditionalGeneration

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common import parse_args, read_pages  # noqa: E402

MODEL = "NAMAA-Space/Qari-OCR-v0.3-VL-2B-Instruct"
REVISION = "dabe11e3990176858b26eacfef3ee16fff1d5970"
MAX_PIXELS = 2560 * 28 * 28
MAX_NEW_TOKENS = 2000
# python-tools/qari-ocr/server.py DEFAULT_PROMPT, verbatim.
PROMPT = (
    "Below is the image of a section from an Arabic document. "
    "Return the plain text exactly as written, preserving all diacritical marks (tashkeel). "
    "Do not hallucinate or add text that is not in the image."
)


def main() -> int:
    a = parse_args(__doc__)
    device = "mps" if torch.backends.mps.is_available() else "cpu"
    model = Qwen2VLForConditionalGeneration.from_pretrained(MODEL, revision=REVISION, torch_dtype="auto").to(device).eval()
    processor = AutoProcessor.from_pretrained(MODEL, revision=REVISION, max_pixels=MAX_PIXELS)

    def read(image: Image.Image) -> tuple[str, dict]:
        messages = [{"role": "user", "content": [
            {"type": "image", "image": image, "max_pixels": MAX_PIXELS}, {"type": "text", "text": PROMPT}]}]
        text = processor.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        images, videos = process_vision_info(messages)
        inputs = processor(text=[text], images=images, videos=videos, padding=True, return_tensors="pt").to(device)
        with torch.no_grad():
            out = model.generate(**inputs, max_new_tokens=MAX_NEW_TOKENS, do_sample=False)
        ids = out[0, inputs["input_ids"].shape[-1]:].tolist()
        result = processor.decode(ids, skip_special_tokens=True, clean_up_tokenization_spaces=False)
        return result.strip(), {"new_tokens": len(ids), "hit_token_cap": len(ids) >= MAX_NEW_TOKENS,
                                "grid_thw": inputs["image_grid_thw"][0].tolist()}

    read_pages(a, read, {"model": MODEL, "revision": REVISION, "device": device, "dtype": str(model.dtype),
                         "prompt": PROMPT, "max_pixels": MAX_PIXELS, "max_new_tokens": MAX_NEW_TOKENS,
                         "torch": torch.__version__, "transformers": transformers.__version__})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
