"""Tests for the HTTP layer of server.py. The model is replaced by a stand-in:
these tests never load torch or the weights.

    uv run --project python-tools/paddleocr-vl pytest -q python-tools/paddleocr-vl
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import server  # noqa: E402


def png(w: int, h: int) -> io.BytesIO:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), "white").save(buf, format="PNG")
    buf.seek(0)
    return buf


class Reader:
    """Records the size of every image it is asked to read."""

    def __init__(self, hit_cap: bool = False) -> None:
        self.sizes: list[tuple[int, int]] = []
        self.hit_cap = hit_cap

    def __call__(self, image: Image.Image) -> tuple[str, bool]:
        self.sizes.append(image.size)
        return f"text {image.width}x{image.height}", self.hit_cap


@pytest.fixture
def ready():
    model = server.Model()
    reader = Reader()
    model.read = reader
    return server.create_app(model).test_client(), reader


def test_health_while_loading():
    resp = server.create_app(server.Model()).test_client().get("/health")
    assert resp.status_code == 503
    assert resp.get_json()["status"] == "loading"


def test_health_after_a_failed_load():
    model = server.Model()
    model.error = "OSError: no weights"
    client = server.create_app(model).test_client()
    resp = client.get("/health")
    assert resp.status_code == 500
    assert resp.get_json()["status"] == "failed"
    assert client.post("/ocr", data={"image": (png(4, 4), "p.png")}).status_code == 500


def test_health_ready_names_the_pinned_revision(ready):
    client, _ = ready
    body = client.get("/health").get_json()
    assert body == {"status": "ready", "model": "PaddlePaddle/PaddleOCR-VL-1.8@104b2c07"}


def test_ocr_reads_the_whole_image(ready):
    client, reader = ready
    body = client.post("/ocr", data={"image": (png(30, 20), "p.png")}).get_json()
    assert body["text"] == "text 30x20"
    assert body["hit_token_cap"] is False
    assert reader.sizes == [(30, 20)]


def test_ocr_without_image_is_a_bad_request(ready):
    client, _ = ready
    assert client.post("/ocr", data={}).status_code == 400


def test_regions_are_cropped_at_their_exact_box_in_order(ready):
    client, reader = ready
    regions = [{"id": "r1", "bbox": [0, 0, 10, 5]}, {"id": "r2", "bbox": [5, 5, 30, 20]}]
    body = client.post("/ocr/regions", data={"image": (png(30, 20), "p.png"),
                                             "regions": json.dumps(regions)}).get_json()
    assert [r["id"] for r in body["results"]] == ["r1", "r2"]
    assert reader.sizes == [(10, 5), (25, 15)]
    assert body["model"].startswith("PaddlePaddle/PaddleOCR-VL-1.8@")


def test_region_box_is_clamped_to_the_image(ready):
    client, reader = ready
    regions = [{"id": "r1", "bbox": [-5, -5, 100, 100]}]
    client.post("/ocr/regions", data={"image": (png(30, 20), "p.png"), "regions": json.dumps(regions)})
    assert reader.sizes == [(30, 20)]


@pytest.mark.parametrize("regions", [
    [{"id": "r1", "bbox": [10, 10, 10, 20]}],  # zero width
    [{"id": "r1", "bbox": [40, 0, 50, 10]}],   # outside the image
    [{"id": "r1", "bbox": [0, 0, 10]}],        # three numbers
    [{"bbox": [0, 0, 10, 10]}],                # no id
])
def test_bad_regions_are_refused_before_any_reading(ready, regions):
    client, reader = ready
    resp = client.post("/ocr/regions", data={"image": (png(30, 20), "p.png"), "regions": json.dumps(regions)})
    assert resp.status_code == 400
    assert reader.sizes == []


def test_token_cap_is_reported(ready):
    client, reader = ready
    reader.hit_cap = True
    body = client.post("/ocr/regions", data={"image": (png(30, 20), "p.png"),
                                             "regions": json.dumps([{"id": "r1", "bbox": [0, 0, 5, 5]}])}).get_json()
    assert body["results"][0]["hit_token_cap"] is True


def test_requests_wait_for_the_model():
    model = server.Model()
    client = server.create_app(model).test_client()
    assert client.post("/ocr", data={"image": (png(4, 4), "p.png")}).status_code == 503


def test_server_binds_loopback(monkeypatch):
    bound = {}

    class App:
        def run(self, host=None, port=None, threaded=None):
            bound.update(host=host, port=port)

    monkeypatch.setattr(server, "create_app", lambda model: App())
    monkeypatch.setattr(server.threading, "Thread", lambda **k: type("T", (), {"start": lambda self: None})())
    monkeypatch.setenv("PORT", "5999")
    monkeypatch.setenv("HOST", "0.0.0.0")
    server.main()
    assert bound == {"host": "127.0.0.1", "port": 5999}
