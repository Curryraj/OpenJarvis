"""A deep_research agent must get its knowledge tools on the executor path.

The tool wiring is implemented three times — the SSE streaming route, this
executor (used by ``mode="immediate"`` and scheduled ticks), and the CLI — and
they disagree. Only the streaming route grants a ``deep_research`` agent the
knowledge-base tools its class is built around, so the same agent asked the
same question answers from the vault or claims the vault is empty depending on
which path the question arrived through.

Binding them by name from ``config["tools"]`` is not a fix: ``KnowledgeSearchTool()``
constructed with no retriever answers "No knowledge store configured", which is
the same silent failure wearing a different label.
"""

from __future__ import annotations

import pytest

from openjarvis.agents.executor import AgentExecutor
from openjarvis.agents.manager import AgentManager
from openjarvis.core.events import EventBus
from tests.agents.fake_engine import FakeEngine
from tests.agents.scenario_harness import FakeSystem

_CAPTURED: list = []


class _CapturingAgent:
    """Stands in for a real agent class and records the tools it was handed."""

    accepts_tools = True

    def __init__(self, *args, **kwargs):
        _CAPTURED.clear()
        _CAPTURED.extend(kwargs.get("tools") or [])

    def run(self, *args, **kwargs):
        from openjarvis.agents._stubs import AgentResult

        return AgentResult(content="ok", metadata={})


def _register_capturing(agent_type: str):
    from openjarvis.core.registry import AgentRegistry

    AgentRegistry.register_value(agent_type, _CapturingAgent)


def _resolved_tool_names(executor, agent_id) -> list[str]:
    """Names of the tools the executor hands the agent for this tick."""
    try:
        executor.execute_tick(agent_id)
    except Exception:
        # The stand-in agent is deliberately minimal; a downstream failure
        # after construction does not affect what was bound.
        pass
    return [getattr(getattr(t, "spec", None), "name", "") for t in _CAPTURED]


class TestDeepResearchKnowledgeTools:
    def test_knowledge_tools_are_granted_by_agent_type(self, tmp_path) -> None:
        _register_capturing("deep_research")

        engine = FakeEngine([{"content": "ok"}])
        mgr = AgentManager(db_path=str(tmp_path / "agents.db"))
        agent = mgr.create_agent(
            "researcher",
            agent_type="deep_research",
            # Deliberately does NOT name the knowledge tools — the agent class
            # grants them, exactly as the streaming path does.
            config={"system_prompt": "research", "tools": ["think"]},
        )
        mgr.send_message(agent["id"], "what did I decide?", mode="immediate")

        executor = AgentExecutor(manager=mgr, event_bus=EventBus())
        executor.set_system(FakeSystem(engine=engine))

        names = _resolved_tool_names(executor, agent["id"])
        assert "knowledge_search" in names, (
            f"deep_research agent got {names} — the knowledge tools its class "
            "is built around were not bound on the executor path"
        )

    def test_other_agent_types_are_unaffected(self, tmp_path) -> None:
        _register_capturing("monitor_operative")

        engine = FakeEngine([{"content": "ok"}])
        mgr = AgentManager(db_path=str(tmp_path / "agents.db"))
        agent = mgr.create_agent(
            "monitor",
            agent_type="monitor_operative",
            config={"system_prompt": "watch", "tools": ["think"]},
        )
        mgr.send_message(agent["id"], "hello", mode="immediate")

        executor = AgentExecutor(manager=mgr, event_bus=EventBus())
        executor.set_system(FakeSystem(engine=engine))

        names = _resolved_tool_names(executor, agent["id"])
        assert "knowledge_search" not in names


class _ToolUsingAgent:
    """Returns a result carrying tool_results, as a real agent would."""

    accepts_tools = True

    def __init__(self, *args, **kwargs):
        pass

    def run(self, *args, **kwargs):
        from openjarvis.agents._stubs import AgentResult
        from openjarvis.core.types import ToolResult

        return AgentResult(
            content="answered from the vault",
            tool_results=[
                ToolResult(
                    tool_name="knowledge_search",
                    content="**Result 1:** [obsidian] Financial Independence Plan",
                    success=True,
                    latency_seconds=0.42,
                    metadata={"arguments": '{"query": "financial independence"}'},
                )
            ],
        )


class TestToolCallPersistence:
    """A tick that used tools must say so in the stored message.

    The SSE route persists tool_calls; this path dropped them, so the cockpit
    showed no tool activity for immediate or scheduled ticks and the
    "did the agent actually use its tools?" question was unanswerable for
    every tick that did not arrive over SSE.
    """

    def test_tool_calls_are_persisted(self, tmp_path) -> None:
        from openjarvis.core.registry import AgentRegistry

        AgentRegistry.register_value("deep_research", _ToolUsingAgent)

        mgr = AgentManager(db_path=str(tmp_path / "agents.db"))
        agent = mgr.create_agent(
            "researcher",
            agent_type="deep_research",
            config={"system_prompt": "research", "tools": ["think"]},
        )
        mgr.send_message(agent["id"], "what did I decide?", mode="immediate")

        executor = AgentExecutor(manager=mgr, event_bus=EventBus())
        executor.set_system(FakeSystem(engine=FakeEngine([{"content": "ok"}])))
        try:
            executor.execute_tick(agent["id"])
        except Exception:
            pass

        replies = [
            m
            for m in mgr.list_messages(agent["id"])
            if m["direction"] == "agent_to_user"
        ]
        assert replies, "no agent response was stored"
        calls = replies[0].get("tool_calls")
        assert calls, f"tool_calls not persisted: {replies[0]}"
        assert calls[0]["tool"] == "knowledge_search"
        assert calls[0]["success"] is True
        assert "financial independence" in calls[0]["arguments"]

    def test_a_tick_with_no_tools_stores_null(self, tmp_path) -> None:
        from openjarvis.core.registry import AgentRegistry

        AgentRegistry.register_value("deep_research", _CapturingAgent)

        mgr = AgentManager(db_path=str(tmp_path / "agents.db"))
        agent = mgr.create_agent(
            "researcher",
            agent_type="deep_research",
            config={"system_prompt": "research", "tools": ["think"]},
        )
        mgr.send_message(agent["id"], "hello", mode="immediate")

        executor = AgentExecutor(manager=mgr, event_bus=EventBus())
        executor.set_system(FakeSystem(engine=FakeEngine([{"content": "ok"}])))
        try:
            executor.execute_tick(agent["id"])
        except Exception:
            pass

        replies = [
            m
            for m in mgr.list_messages(agent["id"])
            if m["direction"] == "agent_to_user"
        ]
        if replies:
            assert not replies[0].get("tool_calls")


class TestLearningLogOnExecutorPath:
    """A tick's tool activity must reach the learning log.

    The cockpit's "last tool call" reads the learning log, which only the SSE
    route wrote. So an agent that ran tools through an immediate or scheduled
    tick showed a stale entry from whenever it last answered over SSE — worse
    than showing nothing, because it looks current.
    """

    def _run_tick(self, tmp_path, agent_cls):
        from openjarvis.core.registry import AgentRegistry

        AgentRegistry.register_value("deep_research", agent_cls)

        mgr = AgentManager(db_path=str(tmp_path / "agents.db"))
        agent = mgr.create_agent(
            "researcher",
            agent_type="deep_research",
            config={"system_prompt": "research", "tools": ["think"]},
        )
        mgr.send_message(agent["id"], "what did I decide?", mode="immediate")

        executor = AgentExecutor(manager=mgr, event_bus=EventBus())
        executor.set_system(FakeSystem(engine=FakeEngine([{"content": "ok"}])))
        try:
            executor.execute_tick(agent["id"])
        except Exception:
            pass
        return mgr, agent["id"]

    def test_tool_call_and_result_are_logged(self, tmp_path) -> None:
        mgr, agent_id = self._run_tick(tmp_path, _ToolUsingAgent)
        log = mgr.list_learning_log(agent_id)

        calls = [e for e in log if e["event_type"] == "tool_call"]
        results = [e for e in log if e["event_type"] == "tool_result"]
        assert calls, f"no tool_call logged: {[e['event_type'] for e in log]}"
        assert results, "no tool_result logged"
        assert calls[0]["data"]["tool"] == "knowledge_search"
        assert "knowledge_search" in calls[0]["description"]
        assert results[0]["data"]["success"] is True

    def test_a_tick_without_tools_logs_nothing(self, tmp_path) -> None:
        mgr, agent_id = self._run_tick(tmp_path, _CapturingAgent)
        log = mgr.list_learning_log(agent_id)
        assert not [e for e in log if e["event_type"] in ("tool_call", "tool_result")]


class TestLatencyAndTiming:
    """Latency is stored in milliseconds, and a tick brackets itself.

    ``latency`` is read by ToolCallCard as ``latency < 1000 ? ms : s``, and the
    SSE route writes milliseconds. ToolResult measures seconds, so a tick that
    stored the raw value rendered a 2.3-second call as "2ms".
    """

    def _run(self, tmp_path, agent_cls):
        from openjarvis.core.registry import AgentRegistry

        AgentRegistry.register_value("deep_research", agent_cls)
        mgr = AgentManager(db_path=str(tmp_path / "agents.db"))
        agent = mgr.create_agent(
            "researcher",
            agent_type="deep_research",
            config={"system_prompt": "research", "tools": ["think"]},
        )
        mgr.send_message(agent["id"], "what did I decide?", mode="immediate")
        executor = AgentExecutor(manager=mgr, event_bus=EventBus())
        executor.set_system(FakeSystem(engine=FakeEngine([{"content": "ok"}])))
        try:
            executor.execute_tick(agent["id"])
        except Exception:
            pass
        return mgr, agent["id"]

    def test_latency_is_milliseconds(self, tmp_path) -> None:
        mgr, agent_id = self._run(tmp_path, _ToolUsingAgent)
        reply = [
            m for m in mgr.list_messages(agent_id) if m["direction"] == "agent_to_user"
        ][0]
        # The fake reports 0.42 seconds.
        assert reply["tool_calls"][0]["latency"] == pytest.approx(420.0)

    def test_tick_is_bracketed_by_query_events(self, tmp_path) -> None:
        mgr, agent_id = self._run(tmp_path, _ToolUsingAgent)
        types = [e["event_type"] for e in mgr.list_learning_log(agent_id)]
        assert "query_start" in types, f"no query_start in {types}"
        assert "query_complete" in types, f"no query_complete in {types}"

    def test_query_complete_records_elapsed_time(self, tmp_path) -> None:
        mgr, agent_id = self._run(tmp_path, _ToolUsingAgent)
        done = [
            e
            for e in mgr.list_learning_log(agent_id)
            if e["event_type"] == "query_complete"
        ]
        assert done, "no query_complete entry"
        data = done[0]["data"]
        assert "elapsed_seconds" in data
        assert data["elapsed_seconds"] >= 0
        assert data.get("response_length") == len("answered from the vault")
