"""Tests for the per-agent tool report.

The report answers one question the cockpit could not previously ask: *which
tools does this agent actually hold at run time, and how does that compare to
what its config asked for?*

That gap is not hypothetical. A ``deep_research`` agent silently received only
the four knowledge-base tools while its ``config["tools"]`` was ignored, and
nothing in the UI or the API could show it — the discrepancy stayed invisible
across 47 recorded messages.
"""

from __future__ import annotations

import pytest

try:
    import fastapi  # noqa: F401

    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

pytestmark = pytest.mark.skipif(not HAS_FASTAPI, reason="fastapi not installed")


@pytest.fixture(autouse=True)
def _registered_tools():
    """Register the tool names these tests reason about.

    ``tests/conftest.py`` clears every registry between tests for hermeticity,
    and re-importing ``openjarvis.tools`` afterwards is a no-op because the
    module is already in ``sys.modules`` — so the registration decorators never
    re-run. Registering explicitly keeps these tests deterministic and about the
    report logic rather than import side effects.
    """
    from openjarvis.core.registry import ToolRegistry
    from openjarvis.server.agent_manager_routes import _BROWSER_SUB_TOOLS

    class _FakeTool:
        pass

    for name in ("think", "knowledge_search", "knowledge_sql", "scan_chunks"):
        ToolRegistry.register_value(name, _FakeTool)
    for name in _BROWSER_SUB_TOOLS:
        ToolRegistry.register_value(name, _FakeTool)
    return ToolRegistry


def _describe(config, agent_type="simple", app_state=None):
    from openjarvis.server.agent_manager_routes import _describe_agent_tools

    return _describe_agent_tools(
        {"agent_type": agent_type, "config": config},
        app_state=app_state,
    )


class TestConfiguredVsBound:
    def test_a_real_tool_is_reported_bound(self) -> None:
        report = _describe({"tools": ["think"]})
        names = [t["name"] for t in report["bound"]]
        assert "think" in names
        assert report["configured"] == ["think"]
        assert report["unresolved"] == []

    def test_unknown_tool_is_reported_not_silently_dropped(self) -> None:
        """The old behaviour logged a warning nobody reads. Surface it."""
        report = _describe({"tools": ["think", "no_such_tool_xyz"]})
        assert report["unresolved"] == ["no_such_tool_xyz"]
        assert "no_such_tool_xyz" not in [t["name"] for t in report["bound"]]
        # The valid one still binds — one bad name must not poison the list.
        assert "think" in [t["name"] for t in report["bound"]]

    def test_browser_meta_tool_expands(self) -> None:
        report = _describe({"tools": ["browser"]})
        names = [t["name"] for t in report["bound"]]
        assert len(names) > 1, "browser should expand to its sub-tools"
        assert all(n.startswith("browser_") for n in names)
        assert "browser" not in names

    def test_empty_config_binds_nothing(self) -> None:
        report = _describe({})
        assert report["bound"] == []
        assert report["configured"] == []
        assert report["counts"]["bound"] == 0


class TestMcpProvidedTools:
    """A configured name can be satisfied by MCP rather than the local registry.

    Classifying it as ``unresolved`` because it is not in ``ToolRegistry`` is
    wrong — and self-contradictory, since the same name then appears in
    ``bound`` from the MCP server.
    """

    @staticmethod
    def _state_with_mcp(*names):
        class _State:
            pass

        state = _State()
        state._mcp_tools_cache = ([], {n: object() for n in names})
        return state

    def test_mcp_satisfies_a_configured_name(self) -> None:
        report = _describe(
            {"tools": ["think", "browser_snapshot"]},
            app_state=self._state_with_mcp("browser_snapshot"),
        )
        assert report["unresolved"] == [], (
            "browser_snapshot is provided by MCP, so it is not unresolved"
        )
        assert "browser_snapshot" in [t["name"] for t in report["bound"]]

    def test_a_name_nothing_provides_is_still_unresolved(self) -> None:
        report = _describe(
            {"tools": ["genuinely_missing"]},
            app_state=self._state_with_mcp("browser_snapshot"),
        )
        assert report["unresolved"] == ["genuinely_missing"]

    def test_no_tool_is_both_bound_and_unresolved(self) -> None:
        report = _describe(
            {"tools": ["think", "browser_snapshot", "nope_xyz"]},
            app_state=self._state_with_mcp("browser_snapshot", "browser_type"),
        )
        bound_names = {t["name"] for t in report["bound"]}
        assert bound_names.isdisjoint(set(report["unresolved"]))


class TestAgentTypeToolsBypassTheRegistry:
    """Agent-type tools are constructed directly, not looked up by name.

    ``_build_deep_research_tools`` imports and instantiates the knowledge tools
    itself. Their registry entries only appear once *something* has imported
    those modules, which in a long-running server does not happen until a
    deep_research agent actually streams. Gating the report on registry
    membership therefore told the truth about the registry and a lie about the
    agent: the live Researcher was reported as holding one agent-type tool when
    it gets four the moment it runs.
    """

    def test_reported_even_when_absent_from_the_registry(self, monkeypatch) -> None:
        from openjarvis.core.registry import ToolRegistry

        # Simulate the server's real state: the knowledge tools are missing
        # from the registry because nothing has imported their modules yet.
        # Patched rather than cleared — _describe_agent_tools calls
        # _ensure_registries_populated(), which reloads from sys.modules and
        # repopulates a cleared registry whenever another test imported them
        # first, making a clear()-based version pass alone and fail in a suite.
        real_contains = ToolRegistry.contains
        knowledge = {"knowledge_search", "knowledge_sql", "scan_chunks"}
        monkeypatch.setattr(
            ToolRegistry,
            "contains",
            classmethod(
                lambda cls, name: False if name in knowledge else real_contains(name)
            ),
        )

        assert not ToolRegistry.contains("knowledge_search"), (
            "precondition: the knowledge tools must look absent"
        )
        report = _describe({"tools": []}, agent_type="deep_research")
        by_type = {t["name"] for t in report["bound"] if t["source"] == "agent_type"}
        assert knowledge <= by_type


class TestMcpOptOut:
    """MCP tools reach every agent whether its config asked for them or not.

    That is usually wanted — an MCP server is a capability of the install. But
    it leaves no way to keep a small local model's tool list short: trimming
    ``config["tools"]`` does nothing, because the nine browser tools arrive
    from MCP regardless. ``mcp_tools: false`` opts an agent out; the default is
    unchanged so existing agents keep every tool they have today.
    """

    @staticmethod
    def _state_with_mcp(*names):
        class _State:
            pass

        state = _State()
        state._mcp_tools_cache = ([], {n: object() for n in names})
        return state

    def test_mcp_tools_included_by_default(self) -> None:
        report = _describe(
            {"tools": ["think"]}, app_state=self._state_with_mcp("browser_click")
        )
        assert "browser_click" in [t["name"] for t in report["bound"]]

    def test_mcp_tools_excluded_when_opted_out(self) -> None:
        report = _describe(
            {"tools": ["think"], "mcp_tools": False},
            app_state=self._state_with_mcp("browser_click"),
        )
        names = [t["name"] for t in report["bound"]]
        assert "browser_click" not in names
        assert "think" in names, "opting out of MCP must not drop the real tools"

    def test_opt_out_does_not_orphan_a_configured_name(self) -> None:
        """A config naming an MCP-only tool while opting out is contradictory.

        Report it as unresolved rather than silently binding or silently
        dropping it — the config asked for something it cannot have.
        """
        report = _describe(
            {"tools": ["mcp_only_widget"], "mcp_tools": False},
            app_state=self._state_with_mcp("mcp_only_widget"),
        )
        assert report["unresolved"] == ["mcp_only_widget"]
        assert report["bound"] == []


class TestDeepResearchReport:
    """The agent type whose bound set is NOT just its configured set."""

    def test_knowledge_tools_are_attributed_to_the_agent_type(self) -> None:
        report = _describe({"tools": ["think"]}, agent_type="deep_research")
        by_source: dict[str, list[str]] = {}
        for t in report["bound"]:
            by_source.setdefault(t["source"], []).append(t["name"])
        # Whether the knowledge tools are present depends on knowledge.db
        # existing, so assert the *attribution* rather than a fixed count.
        assert set(by_source.get("agent_type", [])) <= {
            "knowledge_search",
            "knowledge_sql",
            "scan_chunks",
            "think",
        }
        assert "think" in [t["name"] for t in report["bound"]]

    def test_counts_are_self_consistent(self) -> None:
        report = _describe({"tools": ["think", "nope_xyz"]}, agent_type="deep_research")
        assert report["counts"]["bound"] == len(report["bound"])
        assert report["counts"]["configured"] == len(report["configured"])
        assert report["counts"]["unresolved"] == len(report["unresolved"])

    def test_no_duplicate_tools_when_config_repeats_a_knowledge_tool(self) -> None:
        report = _describe({"tools": ["think", "think"]}, agent_type="deep_research")
        names = [t["name"] for t in report["bound"]]
        assert len(names) == len(set(names)), f"duplicates in {names}"
