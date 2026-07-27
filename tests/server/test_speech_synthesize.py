"""Tests for ``POST /v1/speech/synthesize`` and ``GET /v1/speech/voices``.

The route returns audio bytes rather than a path, so a browser can play the
agent's reply directly. Validation is covered without loading a synthesis
model; the one test that does synthesize is stubbed at the registry.
"""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.core.registry import TTSRegistry  # noqa: E402
from openjarvis.server.api_routes import include_all_routes  # noqa: E402


def _make_client() -> TestClient:
    app = FastAPI()
    include_all_routes(app)
    return TestClient(app)


class _FakeResult:
    def __init__(self, audio=b"RIFF-fake-audio-payload", fmt="wav"):
        self.audio = audio
        self.format = fmt
        self.voice_id = "af_heart"
        self.sample_rate = 24000
        self.duration_seconds = 1.0


@pytest.fixture
def fake_backend(monkeypatch):
    """Register a stub TTS backend so no real model is loaded."""
    backend = MagicMock()
    backend.backend_id = "faketts"
    backend.synthesize.return_value = _FakeResult()
    backend.available_voices.return_value = ["af_heart", "am_adam"]

    monkeypatch.setattr(TTSRegistry, "contains", staticmethod(lambda k: k == "faketts"))
    monkeypatch.setattr(TTSRegistry, "get", staticmethod(lambda k: lambda: backend))
    monkeypatch.setattr(TTSRegistry, "keys", staticmethod(lambda: ["faketts"]))
    return backend


class TestSynthesizeValidation:
    """Bad input is rejected before any model work happens."""

    def test_missing_text_is_rejected(self) -> None:
        resp = _make_client().post("/v1/speech/synthesize", json={})
        assert resp.status_code == 400

    def test_blank_text_is_rejected(self) -> None:
        resp = _make_client().post("/v1/speech/synthesize", json={"text": "   "})
        assert resp.status_code == 400

    def test_overlong_text_is_rejected(self) -> None:
        resp = _make_client().post(
            "/v1/speech/synthesize", json={"text": "a" * 5001}
        )
        assert resp.status_code == 413

    def test_unknown_format_is_rejected(self, fake_backend) -> None:
        resp = _make_client().post(
            "/v1/speech/synthesize",
            json={"text": "hi", "format": "aiff", "backend": "faketts"},
        )
        assert resp.status_code == 400

    @pytest.mark.parametrize("speed", [0.1, 5.0, "fast"])
    def test_bad_speed_is_rejected(self, fake_backend, speed) -> None:
        resp = _make_client().post(
            "/v1/speech/synthesize",
            json={"text": "hi", "speed": speed, "backend": "faketts"},
        )
        assert resp.status_code == 400

    def test_unknown_backend_reports_registered_ones(self, fake_backend) -> None:
        resp = _make_client().post(
            "/v1/speech/synthesize", json={"text": "hi", "backend": "nope"}
        )
        assert resp.status_code == 501
        assert "faketts" in resp.json()["detail"]


class TestSynthesizeSuccess:
    def test_returns_audio_bytes_with_audio_content_type(self, fake_backend) -> None:
        resp = _make_client().post(
            "/v1/speech/synthesize", json={"text": "hello", "backend": "faketts"}
        )
        assert resp.status_code == 200
        assert resp.headers["content-type"] == "audio/wav"
        assert resp.content == b"RIFF-fake-audio-payload"
        assert resp.headers["x-tts-backend"] == "faketts"

    def test_parameters_reach_the_backend(self, fake_backend) -> None:
        _make_client().post(
            "/v1/speech/synthesize",
            json={
                "text": "hello",
                "backend": "faketts",
                "voice": "am_adam",
                "speed": 1.25,
            },
        )
        kwargs = fake_backend.synthesize.call_args.kwargs
        assert kwargs["voice_id"] == "am_adam"
        assert kwargs["speed"] == 1.25

    def test_empty_audio_is_an_error_not_an_empty_200(self, fake_backend) -> None:
        """A silent 200 would look like success to the player."""
        fake_backend.synthesize.return_value = _FakeResult(audio=b"")
        resp = _make_client().post(
            "/v1/speech/synthesize", json={"text": "hello", "backend": "faketts"}
        )
        assert resp.status_code == 500

    def test_backend_is_cached_between_requests(self, fake_backend) -> None:
        """Constructing a backend loads a model — do it once, not per reply."""
        client = _make_client()
        for _ in range(3):
            client.post(
                "/v1/speech/synthesize", json={"text": "hi", "backend": "faketts"}
            )
        assert fake_backend.synthesize.call_count == 3
        cache = client.app.state._tts_backends
        assert list(cache) == ["faketts"]


class TestVoicesRoute:
    def test_lists_voices(self, fake_backend) -> None:
        resp = _make_client().get("/v1/speech/voices", params={"backend": "faketts"})
        assert resp.status_code == 200
        body = resp.json()
        assert body["voices"] == ["af_heart", "am_adam"]
        assert body["default"] == "af_heart"
