"""Tests for the API server routes."""

from __future__ import annotations

import json
from unittest.mock import MagicMock

import pytest

fastapi = pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.core.events import EventBus, EventType  # noqa: E402
from openjarvis.server.app import create_app  # noqa: E402

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_engine(content="Hello from server", models=None):
    engine = MagicMock()
    engine.engine_id = "mock"
    engine.health.return_value = True
    engine.list_models.return_value = models or ["test-model"]
    engine.generate.return_value = {
        "content": content,
        "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
        "model": "test-model",
        "finish_reason": "stop",
    }

    # Set up async stream
    async def mock_stream(
        messages,
        *,
        model,
        temperature=0.7,
        max_tokens=1024,
        **kwargs,
    ):
        for token in ["Hello", " ", "world"]:
            yield token

    engine.stream = mock_stream
    return engine


def _make_agent(content="Hello from agent"):
    from openjarvis.agents._stubs import AgentResult

    agent = MagicMock()
    agent.agent_id = "mock"
    agent.run.return_value = AgentResult(content=content, turns=1)
    return agent


def _test_config():
    from openjarvis.core.config import JarvisConfig

    cfg = JarvisConfig()
    cfg.analytics.enabled = False
    cfg.traces.enabled = False
    return cfg


@pytest.fixture
def client():
    engine = _make_engine()
    app = create_app(engine, "test-model", config=_test_config())
    return TestClient(app)


@pytest.fixture
def client_with_agent():
    engine = _make_engine()
    agent = _make_agent()
    app = create_app(engine, "test-model", agent=agent, config=_test_config())
    return TestClient(app)


# ---------------------------------------------------------------------------
# Chat completions tests
# ---------------------------------------------------------------------------


class _SpyMemoryService:
    """Minimal stand-in capturing memory submissions."""

    def __init__(self) -> None:
        self.submissions: list[tuple[str, str]] = []

    def submit(self, user_text: str, assistant_text: str = "") -> bool:
        self.submissions.append((user_text, assistant_text))
        return True

    def stop(self, timeout: float = 2.0) -> None:
        pass


class TestNonStreamingEngineErrorSurfacing:
    """A failed non-streaming generate() must surface its real message,
    not a bare 500 with no detail (the streaming path already does this
    correctly via an error content-chunk; the non-streaming path had no
    handling at all — see EngineConnectionError above _handle_direct/
    _handle_agent's unguarded calls in chat_completions)."""

    def test_direct_path_surfaces_engine_connection_error(self):
        from openjarvis.engine._base import EngineConnectionError

        engine = _make_engine()
        engine.generate.side_effect = EngineConnectionError(
            "lmstudio engine at http://localhost:3001 returned HTTP 503: "
            "no usable provider key"
        )
        app = create_app(engine, "test-model", config=_test_config())
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
            },
        )

        assert resp.status_code != 500
        assert "no usable provider key" in resp.json()["detail"]

    def test_agent_path_surfaces_engine_connection_error(self):
        from openjarvis.engine._base import EngineConnectionError

        engine = _make_engine()
        agent = _make_agent()
        agent.run.side_effect = EngineConnectionError("engine unreachable at test-host")
        app = create_app(engine, "test-model", agent=agent, config=_test_config())
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "hi"}],
                "stream": False,
            },
        )

        assert resp.status_code != 500
        assert "engine unreachable at test-host" in resp.json()["detail"]


class TestMemoryServiceWiring:
    def test_non_streaming_completion_feeds_memory(self):
        engine = _make_engine(content="remembered reply")
        spy = _SpyMemoryService()
        app = create_app(
            engine,
            "test-model",
            memory_service=spy,
            config=_test_config(),
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "I like jazz"}],
            },
        )
        assert resp.status_code == 200
        assert spy.submissions == [("I like jazz", "remembered reply")]

    def test_agent_completion_feeds_memory(self):
        engine = _make_engine()
        agent = _make_agent(content="agent reply")
        spy = _SpyMemoryService()
        app = create_app(
            engine,
            "test-model",
            agent=agent,
            memory_service=spy,
            config=_test_config(),
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "remember this"}],
            },
        )
        assert resp.status_code == 200
        assert spy.submissions == [("remember this", "agent reply")]

    def test_non_streaming_completion_publishes_completed_exchange(self):
        bus = EventBus(record_history=True)
        engine = _make_engine(content="event reply")
        app = create_app(engine, "test-model", bus=bus, config=_test_config())
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "publish this"}],
            },
        )

        assert resp.status_code == 200
        events = [
            e for e in bus.history if e.event_type == EventType.CHAT_EXCHANGE_COMPLETED
        ]
        assert len(events) == 1
        assert events[0].data["user_text"] == "publish this"
        assert events[0].data["assistant_text"] == "event reply"

    def test_streaming_completion_feeds_memory_without_bus(self):
        engine = _make_engine()
        spy = _SpyMemoryService()
        app = create_app(
            engine,
            "test-model",
            memory_service=spy,
            config=_test_config(),
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "stream remember"}],
                "stream": True,
            },
        )

        assert resp.status_code == 200
        assert "data:" in resp.text
        assert spy.submissions == [("stream remember", "Hello world")]

    def test_streaming_completion_publishes_completed_exchange(self):
        bus = EventBus(record_history=True)
        engine = _make_engine()
        app = create_app(engine, "test-model", bus=bus, config=_test_config())
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "stream event"}],
                "stream": True,
            },
        )

        assert resp.status_code == 200
        assert "data:" in resp.text
        events = [
            e for e in bus.history if e.event_type == EventType.CHAT_EXCHANGE_COMPLETED
        ]
        assert len(events) == 1
        assert events[0].data["user_text"] == "stream event"
        assert events[0].data["assistant_text"] == "Hello world"

    def test_no_memory_service_is_noop(self):
        engine = _make_engine()
        app = create_app(
            engine,
            "test-model",
            config=_test_config(),
        )  # memory_service defaults to None
        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        assert resp.status_code == 200


class _FakeMemoryBackend:
    """Minimal MemoryBackend stand-in — records retrieve() calls."""

    def __init__(self, results=None):
        self._results = results or []
        self.retrieve_calls: list[str] = []

    def retrieve(self, query, *, top_k=5, **kwargs):
        self.retrieve_calls.append(query)
        return list(self._results)


def _config_without_auto_inject():
    """A config with context_from_memory explicitly off — the documented
    default in the shipped config.toml (os/TEAM.md "Memory: on-demand, not
    auto-injected"), even though the JarvisConfig code default is True."""
    cfg = _test_config()
    cfg.agent.context_from_memory = False
    return cfg


class TestOnDemandMemoryRetrieval:
    """Regression: the web cockpit's plain Chat page only ever streams
    (frontend/src/lib/sse.ts hardcodes ``stream: true``, no toggle), and
    ``_handle_stream`` bypasses the agent entirely by its own docstring —
    so a fact captured by the auto-fact service was unreachable from that
    page no matter how the in-process ``agent`` was configured, since a
    streamed request never consults it. These tests exercise the on-demand
    replacement in ``routes.py`` (``_retrieve_memory_on_demand``), which
    gives the model one bounded, non-streamed decision turn with only
    ``memory_search`` bound before the real streamed answer begins.
    """

    @staticmethod
    def _decision_engine(tool_calls=None):
        """An engine whose generate() (the decision call) returns the given
        tool_calls, and whose stream() records the messages it was given."""
        engine = _make_engine()
        engine.generate.return_value = {
            "content": "",
            "tool_calls": tool_calls or [],
        }
        captured: dict = {}

        async def mock_stream(messages, *, model, temperature=0.7, max_tokens=1024, **kwargs):
            captured["messages"] = list(messages)
            for token in ["ok"]:
                yield token

        engine.stream = mock_stream
        engine._captured = captured
        return engine

    def test_streaming_folds_in_results_when_model_calls_memory_search(self):
        from openjarvis.tools.storage._stubs import RetrievalResult

        backend = _FakeMemoryBackend(
            results=[
                RetrievalResult(
                    content="test canary phrase is purple giraffe 7742",
                    score=0.91,
                    source="memory_fact",
                    metadata={},
                )
            ]
        )
        engine = self._decision_engine(
            tool_calls=[
                {
                    "id": "call_1",
                    "name": "memory_search",
                    "arguments": '{"query": "canary phrase"}',
                }
            ]
        )
        app = create_app(
            engine,
            "test-model",
            config=_config_without_auto_inject(),
            memory_backend=backend,
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "what's my canary phrase?"}],
                "stream": True,
            },
        )

        assert resp.status_code == 200
        assert backend.retrieve_calls == ["canary phrase"]
        streamed_contents = [m.content for m in engine._captured["messages"]]
        assert any("purple giraffe 7742" in c for c in streamed_contents)

    def test_streaming_leaves_messages_unchanged_when_model_declines(self):
        backend = _FakeMemoryBackend(results=[])
        engine = self._decision_engine(tool_calls=[])  # model calls nothing
        app = create_app(
            engine,
            "test-model",
            config=_config_without_auto_inject(),
            memory_backend=backend,
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "what's 2 + 2?"}],
                "stream": True,
            },
        )

        assert resp.status_code == 200
        assert backend.retrieve_calls == []
        # Only the identity system prompt (_ensure_identity_prompt) plus the
        # original user turn — no memory-search results message appended.
        streamed_contents = [m.content for m in engine._captured["messages"]]
        assert streamed_contents[-1] == "what's 2 + 2?"
        assert len(streamed_contents) == 2

    def test_no_memory_backend_is_a_noop(self):
        """No memory_backend configured at all — must not error, and the
        decision call must never be attempted (nothing to search)."""
        engine = self._decision_engine()
        app = create_app(
            engine,
            "test-model",
            config=_config_without_auto_inject(),
            # memory_backend omitted -> None
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "hello"}],
                "stream": True,
            },
        )

        assert resp.status_code == 200
        engine.generate.assert_not_called()

    def test_non_streaming_without_agent_uses_on_demand_retrieval(self):
        from openjarvis.tools.storage._stubs import RetrievalResult

        backend = _FakeMemoryBackend(
            results=[
                RetrievalResult(
                    content="likes hiking", score=0.8, source="memory_fact", metadata={}
                )
            ]
        )
        engine = _make_engine(content="final answer")
        engine.generate.return_value = {
            "content": "",
            "tool_calls": [
                {
                    "id": "call_1",
                    "name": "memory_search",
                    "arguments": '{"query": "hobbies"}',
                }
            ],
        }
        app = create_app(
            engine,
            "test-model",
            config=_config_without_auto_inject(),
            memory_backend=backend,
            # agent omitted -> None, so on-demand retrieval should run
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "what do I like?"}],
            },
        )

        assert resp.status_code == 200
        assert backend.retrieve_calls == ["hobbies"]

    def test_non_streaming_with_agent_skips_on_demand_retrieval(self):
        """When an in-process agent exists (non-streaming path), it already
        owns memory_search via its own tool-calling loop — the on-demand
        decision call here would be redundant, so it must not run."""
        backend = _FakeMemoryBackend()
        engine = _make_engine()
        agent = _make_agent(content="agent reply")
        app = create_app(
            engine,
            "test-model",
            agent=agent,
            config=_config_without_auto_inject(),
            memory_backend=backend,
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "what do I like?"}],
            },
        )

        assert resp.status_code == 200
        engine.generate.assert_not_called()
        assert backend.retrieve_calls == []

    def test_decision_call_failure_falls_back_gracefully(self):
        """A broken engine/backend during the decision step must not break
        the actual chat response."""
        backend = _FakeMemoryBackend()
        engine = _make_engine()
        engine.generate.side_effect = RuntimeError("engine unavailable")
        app = create_app(
            engine,
            "test-model",
            config=_config_without_auto_inject(),
            memory_backend=backend,
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "hello"}],
                "stream": True,
            },
        )

        assert resp.status_code == 200
        assert "data:" in resp.text


class TestChatCompletions:
    def test_basic_completion(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["object"] == "chat.completion"
        assert data["choices"][0]["message"]["content"] == "Hello from server"

    def test_completion_has_usage(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        data = resp.json()
        assert data["usage"]["total_tokens"] == 8

    def test_completion_has_id(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        data = resp.json()
        assert data["id"].startswith("chatcmpl-")

    def test_custom_temperature(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
                "temperature": 0.1,
            },
        )
        assert resp.status_code == 200

    def test_with_system_message(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [
                    {"role": "system", "content": "Be helpful"},
                    {"role": "user", "content": "Hello"},
                ],
            },
        )
        assert resp.status_code == 200

    def test_with_tools(self):
        engine = _make_engine()
        engine.generate.return_value = {
            "content": "",
            "tool_calls": [
                {"id": "c1", "name": "calc", "arguments": '{"expr":"2+2"}'},
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
            "model": "test-model",
            "finish_reason": "tool_calls",
        }
        app = create_app(engine, "test-model", config=_test_config())
        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Calc"}],
                "tools": [{"type": "function", "function": {"name": "calc"}}],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["choices"][0]["message"]["tool_calls"] is not None

    def test_agent_mode(self, client_with_agent):
        resp = client_with_agent.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        assert data["choices"][0]["message"]["content"] == "Hello from agent"

    def test_with_tools_bypasses_agent(self):
        """Regression for #414.

        When the client passes explicit `tools` AND an agent is
        registered, the request must go to `_handle_direct` (which
        preserves tool_calls from the engine) rather than `_handle_agent`
        (which calls `agent.run()` ignoring `request_body.tools` and
        returns only `result.content`, dropping tool_calls and
        substituting whatever generic content the agent's re-prompted
        LLM produced).
        """
        engine = _make_engine()
        engine.generate.return_value = {
            "content": "",
            "tool_calls": [
                {"id": "c1", "name": "list_files", "arguments": '{"directory":"/tmp"}'},
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
            "model": "test-model",
            "finish_reason": "tool_calls",
        }
        agent = _make_agent(content="GENERIC AGENT FILLER")
        app = create_app(engine, "test-model", agent=agent, config=_test_config())
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Use list_files on /tmp."}],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "list_files",
                            "parameters": {
                                "type": "object",
                                "properties": {"directory": {"type": "string"}},
                                "required": ["directory"],
                            },
                        },
                    },
                ],
            },
        )
        assert resp.status_code == 200
        msg = resp.json()["choices"][0]["message"]
        # The engine's tool_calls must survive — proves we bypassed
        # _handle_agent and reached _handle_direct.
        assert msg["tool_calls"] is not None
        assert msg["tool_calls"][0]["function"]["name"] == "list_files"
        # Content must be the engine's empty string, NOT the agent's
        # filler. If this assertion fails, the agent ran and produced
        # filler content while dropping the real tool_calls — exactly
        # the bug #414 reported.
        assert msg["content"] == ""
        assert "GENERIC AGENT FILLER" not in (msg["content"] or "")
        # And the engine was actually called (proves we hit _handle_direct
        # rather than short-circuiting somewhere else).
        assert engine.generate.called
        # And the agent was NOT called (proves the bypass worked).
        assert not agent.run.called

    def test_without_tools_still_uses_agent(self, client_with_agent):
        """Counterpart to test_with_tools_bypasses_agent: when no tools
        are requested, the agent path is still used (preserves existing
        behavior for plain chat through an agent)."""
        resp = client_with_agent.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        assert resp.status_code == 200
        data = resp.json()
        # No tools → agent path → agent's content surfaces.
        assert data["choices"][0]["message"]["content"] == "Hello from agent"

    def test_instrumented_engine_unwrapped_to_avoid_dual_telemetry(self):
        """Regression for the leaderboard wonky-values bug.

        When `app.state.engine` is already an `InstrumentedEngine` (which is
        the common case when the server was constructed with telemetry
        wired in), `_handle_direct` MUST NOT wrap it again with
        `instrumented_generate`. Both layers publish `TELEMETRY_RECORD`
        events, so wrapping twice would double-count every call into the
        leaderboard pipeline and inflate per-token energy / FLOPs metrics
        by 2× on every request — the dominant contributor to the bimodal
        Wh/token distribution on the public leaderboard.

        The fix unwraps the engine via `engine._inner` before passing it
        to `instrumented_generate`. This test pins that contract.
        """
        from openjarvis.core.events import EventBus, EventType
        from openjarvis.telemetry.instrumented_engine import InstrumentedEngine

        # Build a fresh engine + bus and explicitly wrap with
        # InstrumentedEngine (mirrors the production app construction).
        inner_engine = _make_engine(content="Telemetry test")
        bus = EventBus()
        wrapped = InstrumentedEngine(inner_engine, bus=bus)

        received_records = []
        bus.subscribe(
            EventType.TELEMETRY_RECORD,
            lambda data: received_records.append(data),
        )

        app = create_app(wrapped, "test-model", config=_test_config())
        app.state.bus = bus
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "hello"}],
            },
        )
        assert resp.status_code == 200

        # Exactly ONE telemetry record — not two. Pre-fix this asserted 2.
        assert len(received_records) == 1, (
            f"Expected exactly one TELEMETRY_RECORD event per request "
            f"(got {len(received_records)}). When `app.state.engine` is "
            f"already an InstrumentedEngine, routes.py must not also fire "
            f"`instrumented_generate` — both layers publish and double "
            f"the leaderboard's per-request counts."
        )

        # And the surviving record must be the InstrumentedEngine's
        # FULL record (with token_counting_version stamped, ready for
        # the leaderboard's current_methodology_only=True filter).
        # If routes.py had instead unwrapped engine._inner and routed
        # through the lightweight `instrumented_generate`, the record
        # would carry no version stamp and `current_methodology_only`
        # would drop it from leaderboard sums entirely. Pin that
        # contract — see the adversarial review on PR #498.
        from openjarvis.core.types import TOKEN_COUNTING_VERSION

        rec = received_records[0].data["record"]
        assert rec.token_counting_version == TOKEN_COUNTING_VERSION, (
            "InstrumentedEngine path must stamp the methodology version "
            "so the leaderboard's current-methodology filter accepts the "
            "record."
        )

    def test_agent_with_conversation(self, client_with_agent):
        resp = client_with_agent.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [
                    {"role": "system", "content": "Be helpful"},
                    {"role": "user", "content": "Hello"},
                ],
            },
        )
        assert resp.status_code == 200

    def test_streaming(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
                "stream": True,
            },
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")
        # Parse SSE events
        lines = resp.text.strip().split("\n")
        data_lines = [ln for ln in lines if ln.startswith("data:")]
        assert len(data_lines) > 0
        # Last should be [DONE]
        assert data_lines[-1].strip() == "data: [DONE]"

    def test_streaming_content(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
                "stream": True,
            },
        )
        # Collect content tokens from stream
        content = ""
        for line in resp.text.strip().split("\n"):
            if line.startswith("data:") and "[DONE]" not in line:
                data = json.loads(line[5:].strip())
                choices = data.get("choices", [{}])
                delta_content = (
                    choices[0]
                    .get(
                        "delta",
                        {},
                    )
                    .get("content")
                )
                if delta_content:
                    content += delta_content
        assert content == "Hello world"

    def test_streaming_with_tools_emits_tool_calls_and_bypasses_agent(self):
        """Regression for the streaming analog of #414.

        When the client streams (`stream:true`) WITH explicit `tools`, the
        response must carry the model's real tool_calls (sourced from
        engine.stream_full) and a finish_reason of "tool_calls" — NOT route
        through the agent bridge, which ignores request_body.tools, runs the
        agent's own tool loop, and word-splits generic filler content,
        dropping the tool_calls the caller asked for.
        """
        from openjarvis.core.events import EventBus
        from openjarvis.engine._stubs import StreamChunk

        engine = _make_engine()

        async def mock_stream_full(
            messages,
            *,
            model,
            temperature=0.7,
            max_tokens=1024,
            **kwargs,
        ):
            # Ollama-shape: a complete tool_call arrives in a single chunk
            # carrying finish_reason="tool_calls".
            yield StreamChunk(
                tool_calls=[
                    {
                        "index": 0,
                        "id": "call_1",
                        "type": "function",
                        "function": {
                            "name": "get_weather",
                            "arguments": '{"city": "Paris"}',
                        },
                    }
                ],
                finish_reason="tool_calls",
            )

        engine.stream_full = mock_stream_full
        # bus present + agent registered == the exact live condition under
        # which the pre-fix code routed to the (broken) agent stream bridge.
        agent = _make_agent(content="GENERIC AGENT FILLER")
        app = create_app(
            engine,
            "test-model",
            agent=agent,
            bus=EventBus(),
            config=_test_config(),
        )
        client = TestClient(app)

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [
                    {"role": "user", "content": "Weather in Paris? Use get_weather."}
                ],
                "tools": [
                    {
                        "type": "function",
                        "function": {
                            "name": "get_weather",
                            "parameters": {
                                "type": "object",
                                "properties": {"city": {"type": "string"}},
                                "required": ["city"],
                            },
                        },
                    }
                ],
                "stream": True,
            },
        )
        assert resp.status_code == 200
        assert "text/event-stream" in resp.headers.get("content-type", "")

        tool_call_names: list[str] = []
        finish_reasons: list[str] = []
        collected_content = ""
        for line in resp.text.strip().split("\n"):
            if not line.startswith("data:") or "[DONE]" in line:
                continue
            data = json.loads(line[5:].strip())
            choice = data.get("choices", [{}])[0]
            delta = choice.get("delta", {})
            for tc in delta.get("tool_calls") or []:
                tool_call_names.append(tc["function"]["name"])
            if delta.get("content"):
                collected_content += delta["content"]
            if choice.get("finish_reason"):
                finish_reasons.append(choice["finish_reason"])

        # The real tool_call must be streamed through to the client.
        assert "get_weather" in tool_call_names
        # finish_reason must signal tool_calls, not a plain stop.
        assert "tool_calls" in finish_reasons
        # The agent's filler must NOT have been streamed...
        assert "GENERIC AGENT FILLER" not in collected_content
        # ...and the agent must not have been invoked at all.
        assert not agent.run.called

    def test_finish_reason_default(self, client):
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "Hello"}],
            },
        )
        data = resp.json()
        assert data["choices"][0]["finish_reason"] == "stop"


# ---------------------------------------------------------------------------
# Identity system-prompt injection (#540)
# ---------------------------------------------------------------------------


def _make_capturing_engine(captured: list):
    """Like ``_make_engine`` but records the messages each path receives.

    ``engine.generate`` is a MagicMock so ``call_args`` works on the
    direct/non-stream path. ``engine.stream`` / ``engine.stream_full`` are
    plain async-generator FUNCTIONS, so they capture their ``messages``
    argument into the shared *captured* list from inside the generator body
    (``call_args`` does not apply to plain functions).
    """
    engine = MagicMock()
    engine.engine_id = "mock"
    engine.health.return_value = True
    engine.list_models.return_value = ["test-model"]
    engine.generate.return_value = {
        "content": "ok",
        "usage": {"prompt_tokens": 5, "completion_tokens": 3, "total_tokens": 8},
        "model": "test-model",
        "finish_reason": "stop",
    }

    async def mock_stream(messages, *, model, temperature=0.7, max_tokens=1024, **kw):
        captured.append(messages)
        for token in ["Hello", " ", "world"]:
            yield token

    async def mock_stream_full(
        messages, *, model, temperature=0.7, max_tokens=1024, **kw
    ):
        from openjarvis.engine._stubs import StreamChunk

        captured.append(messages)
        yield StreamChunk(content="ok", finish_reason="stop")

    engine.stream = mock_stream
    engine.stream_full = mock_stream_full
    return engine


def _identity_config():
    from openjarvis.core.config import JarvisConfig

    cfg = JarvisConfig()
    cfg.agent.default_system_prompt = "You are OpenJarvis."
    cfg.analytics.enabled = False
    return cfg


class TestIdentityPromptInjection:
    """Regression for #540.

    The desktop UI posts only user/assistant turns to the
    OpenAI-compatible ``/v1/chat/completions`` endpoint, so the engine never
    saw OpenJarvis's identity system prompt and the model answered from its
    training identity ("I'm Claude", "I am Qwen", ...). The engine-direct
    server handlers must now inject ``agent.default_system_prompt`` whenever
    the client omits a system message — and must NOT inject a second one when
    the client already supplies their own.
    """

    def test_stream_injects_identity_when_absent(self):
        captured: list = []
        engine = _make_capturing_engine(captured)
        client = TestClient(create_app(engine, "test-model", config=_identity_config()))

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "who are you?"}],
                "stream": True,
            },
        )
        assert resp.status_code == 200
        # Drain the stream so the generator body runs and records messages.
        _ = resp.text
        assert captured, "engine.stream was never called"
        msgs = captured[-1]
        assert msgs[0].role.value == "system"
        assert "OpenJarvis" in msgs[0].content

    def test_stream_no_double_injection_when_client_supplies_system(self):
        captured: list = []
        engine = _make_capturing_engine(captured)
        client = TestClient(create_app(engine, "test-model", config=_identity_config()))

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [
                    {"role": "system", "content": "Be terse."},
                    {"role": "user", "content": "who are you?"},
                ],
                "stream": True,
            },
        )
        assert resp.status_code == 200
        _ = resp.text
        msgs = captured[-1]
        system_msgs = [m for m in msgs if m.role.value == "system"]
        assert len(system_msgs) == 1
        assert system_msgs[0].content == "Be terse."

    def test_direct_injects_identity_when_absent(self):
        captured: list = []
        engine = _make_capturing_engine(captured)
        # No agent -> non-stream request goes through _handle_direct.
        client = TestClient(create_app(engine, "test-model", config=_identity_config()))

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "who are you?"}],
            },
        )
        assert resp.status_code == 200
        assert engine.generate.called
        msgs = engine.generate.call_args.args[0]
        assert msgs[0].role.value == "system"
        assert "OpenJarvis" in msgs[0].content

    def test_direct_no_double_injection_when_client_supplies_system(self):
        captured: list = []
        engine = _make_capturing_engine(captured)
        client = TestClient(create_app(engine, "test-model", config=_identity_config()))

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [
                    {"role": "system", "content": "Be terse."},
                    {"role": "user", "content": "who are you?"},
                ],
            },
        )
        assert resp.status_code == 200
        msgs = engine.generate.call_args.args[0]
        system_msgs = [m for m in msgs if m.role.value == "system"]
        assert len(system_msgs) == 1
        assert system_msgs[0].content == "Be terse."

    def test_stream_tools_injects_identity_when_absent(self):
        captured: list = []
        engine = _make_capturing_engine(captured)
        client = TestClient(create_app(engine, "test-model", config=_identity_config()))

        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "who are you?"}],
                "tools": [{"type": "function", "function": {"name": "calc"}}],
                "stream": True,
            },
        )
        assert resp.status_code == 200
        _ = resp.text
        assert captured, "engine.stream_full was never called"
        msgs = captured[-1]
        assert msgs[0].role.value == "system"
        assert "OpenJarvis" in msgs[0].content


# ---------------------------------------------------------------------------
# Models endpoint tests
# ---------------------------------------------------------------------------


class TestModelsEndpoint:
    def test_list_models(self, client):
        resp = client.get("/v1/models")
        assert resp.status_code == 200
        data = resp.json()
        assert data["object"] == "list"
        assert len(data["data"]) == 1
        assert data["data"][0]["id"] == "test-model"

    def test_model_object_format(self, client):
        resp = client.get("/v1/models")
        data = resp.json()
        model = data["data"][0]
        assert model["object"] == "model"
        assert "owned_by" in model

    def test_multiple_models(self):
        engine = _make_engine(models=["model-a", "model-b", "model-c"])
        app = create_app(engine, "model-a", config=_test_config())
        client = TestClient(app)
        resp = client.get("/v1/models")
        data = resp.json()
        assert len(data["data"]) == 3


# ---------------------------------------------------------------------------
# Health endpoint tests
# ---------------------------------------------------------------------------


class TestHealthEndpoint:
    def test_healthy(self, client):
        resp = client.get("/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"

    def test_unhealthy(self):
        engine = _make_engine()
        engine.health.return_value = False
        app = create_app(engine, "test-model", config=_test_config())
        client = TestClient(app)
        resp = client.get("/health")
        assert resp.status_code == 503


# ---------------------------------------------------------------------------
# App creation tests
# ---------------------------------------------------------------------------


class TestCreateApp:
    def test_app_state(self):
        engine = _make_engine()
        app = create_app(engine, "test-model", config=_test_config())
        assert app.state.engine is engine
        assert app.state.model == "test-model"

    def test_app_with_agent(self):
        engine = _make_engine()
        agent = _make_agent()
        app = create_app(engine, "test-model", agent=agent, config=_test_config())
        assert app.state.agent is agent

    def test_app_without_agent(self):
        engine = _make_engine()
        app = create_app(engine, "test-model", config=_test_config())
        assert app.state.agent is None


# ---------------------------------------------------------------------------
# Trace recording — regression coverage for the empty-traces.db bug
# (TraceCollector was never wired into the server chat endpoints).
# ---------------------------------------------------------------------------


def _traces_enabled_config(tmp_path):
    """A config with traces explicitly enabled, isolated to *tmp_path*.

    ``create_app`` only builds a trace store when ``config.traces.enabled`` is
    true (server/app.py). Relying on the ambient ``load_config()`` made these
    tests fail on any machine whose ``~/.openjarvis/config.toml`` disables
    traces; pinning an explicit config + tmp db keeps them hermetic and
    parallel-safe under ``pytest -n auto``.
    """
    from openjarvis.core.config import JarvisConfig

    cfg = JarvisConfig()
    cfg.traces.enabled = True
    cfg.traces.db_path = str(tmp_path / "traces.db")
    cfg.analytics.enabled = False
    return cfg


class TestTraceRecording:
    def test_agent_completion_creates_trace(self, tmp_path):
        """A non-streaming agent completion records exactly one trace.

        The collector is the single writer: it saves directly and also
        publishes TRACE_COMPLETE, but the store is NOT subscribed to the bus
        (see server/app.py), so the trace is persisted exactly once. If the
        store were re-subscribed, the collector's second save would raise
        IntegrityError on the trace_id primary key and the request would 500 —
        so asserting 200 + count == 1 guards that double-save regression.
        """
        from openjarvis.core.events import EventBus

        engine = _make_engine()
        agent = _make_agent(content="traced reply")
        app = create_app(
            engine,
            "test-model",
            agent=agent,
            bus=EventBus(record_history=False),
            config=_traces_enabled_config(tmp_path),
        )
        store = app.state.trace_store
        assert store is not None, "traces explicitly enabled → store should exist"
        assert store.count() == 0

        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "What is 2+2?"}],
            },
        )
        assert resp.status_code == 200
        assert resp.json()["choices"][0]["message"]["content"] == "traced reply"

        assert store.count() == 1  # not 2 — double-save must be idempotent
        trace = store.list_traces(limit=1)[0]
        assert trace.query == "What is 2+2?"
        assert trace.result == "traced reply"

    def test_streaming_completion_creates_trace(self, tmp_path):
        """A streamed completion (no agent) records the assembled response."""
        engine = _make_engine()
        app = create_app(engine, "test-model", config=_traces_enabled_config(tmp_path))
        store = app.state.trace_store
        assert store is not None
        assert store.count() == 0

        client = TestClient(app)
        resp = client.post(
            "/v1/chat/completions",
            json={
                "model": "test-model",
                "messages": [{"role": "user", "content": "stream please"}],
                "stream": True,
            },
        )
        assert resp.status_code == 200
        # Drain the SSE body so the streaming generator runs to completion.
        assert "data:" in resp.text

        assert store.count() == 1
        trace = store.list_traces(limit=1)[0]
        assert trace.query == "stream please"
        # _make_engine streams "Hello", " ", "world".
        assert trace.result == "Hello world"
