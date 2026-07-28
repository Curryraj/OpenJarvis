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
