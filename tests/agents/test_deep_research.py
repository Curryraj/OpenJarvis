"""Tests for DeepResearchAgent -- multi-hop retrieval with citations."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from openjarvis.agents._stubs import AgentResult
from openjarvis.agents.deep_research import DeepResearchAgent
from openjarvis.connectors.store import KnowledgeStore
from openjarvis.core.registry import AgentRegistry
from openjarvis.tools.knowledge_search import KnowledgeSearchTool

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def mock_engine():
    engine = MagicMock()
    engine.engine_id = "mock"
    engine.health.return_value = True
    return engine


@pytest.fixture
def store(tmp_path):
    s = KnowledgeStore(db_path=str(tmp_path / "dr_test.db"))
    s.store(
        content="Kubernetes migration proposed by Sarah",
        source="slack",
        doc_type="message",
        author="sarah",
    )
    s.store(
        content="Cost analysis shows 40% increase",
        source="gdrive",
        doc_type="document",
        author="sarah",
    )
    s.store(
        content="Migration approved March 8",
        source="gmail",
        doc_type="email",
        author="mike",
    )
    return s


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_engine_response(content, tool_calls=None):
    result = {
        "content": content,
        "usage": {
            "prompt_tokens": 50,
            "completion_tokens": 50,
            "total_tokens": 100,
        },
        "model": "test-model",
        "finish_reason": "stop",
    }
    if tool_calls:
        result["tool_calls"] = tool_calls
        result["finish_reason"] = "tool_calls"
    return result


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_agent_registration():
    """DeepResearchAgent registers under 'deep_research'."""
    AgentRegistry.register_value("deep_research", DeepResearchAgent)
    assert AgentRegistry.contains("deep_research")


def test_agent_produces_result(mock_engine, store):
    """Engine returns final answer directly -- verify AgentResult has content."""
    mock_engine.generate.return_value = _make_engine_response(
        "Based on my research, the Kubernetes migration was approved."
    )
    ks_tool = KnowledgeSearchTool(store=store)
    agent = DeepResearchAgent(mock_engine, "test-model", tools=[ks_tool])
    result = agent.run("What happened with the Kubernetes migration?")
    assert isinstance(result, AgentResult)
    assert "migration" in result.content.lower() or "Kubernetes" in result.content
    assert result.turns == 1
    assert result.tool_results == []


def test_agent_uses_knowledge_search(mock_engine, store):
    """Engine returns tool_call first, then final answer; verify tool was called."""
    tool_call_response = _make_engine_response(
        "",
        tool_calls=[
            {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": "knowledge_search",
                    "arguments": json.dumps({"query": "Kubernetes migration"}),
                },
            }
        ],
    )
    final_response = _make_engine_response(
        "The Kubernetes migration was proposed by Sarah and approved by Mike."
    )
    mock_engine.generate.side_effect = [tool_call_response, final_response]

    ks_tool = KnowledgeSearchTool(store=store)
    agent = DeepResearchAgent(mock_engine, "test-model", tools=[ks_tool])
    result = agent.run("Tell me about the Kubernetes migration")

    assert result.turns == 2
    assert len(result.tool_results) == 1
    assert result.tool_results[0].tool_name == "knowledge_search"
    assert result.tool_results[0].success is True
    assert "migration" in result.content.lower() or "Kubernetes" in result.content


def test_agent_respects_max_turns(mock_engine, store):
    """Engine always returns tool_calls; verify turns <= max_turns."""
    always_search = _make_engine_response(
        "",
        tool_calls=[
            {
                "id": "call_loop",
                "type": "function",
                "function": {
                    "name": "knowledge_search",
                    "arguments": json.dumps({"query": "migration"}),
                },
            }
        ],
    )
    mock_engine.generate.return_value = always_search

    ks_tool = KnowledgeSearchTool(store=store)
    agent = DeepResearchAgent(mock_engine, "test-model", tools=[ks_tool], max_turns=3)
    result = agent.run("Keep searching forever")

    assert result.turns == 3
    assert result.metadata.get("max_turns_exceeded") is True
    assert len(result.tool_results) == 3


def test_agent_system_prompt_mentions_research(mock_engine, store):
    """System message contains 'research' and 'source'."""
    mock_engine.generate.return_value = _make_engine_response("Done.")

    ks_tool = KnowledgeSearchTool(store=store)
    agent = DeepResearchAgent(mock_engine, "test-model", tools=[ks_tool])
    agent.run("test")

    call_args = mock_engine.generate.call_args
    messages = call_args[0][0]
    system_msg = messages[0]
    assert system_msg.role.value == "system"
    assert "research" in system_msg.content.lower()
    assert "source" in system_msg.content.lower()


def test_agent_defaults():
    """Verify agent_id, default max_turns, temperature, max_tokens."""
    assert DeepResearchAgent.agent_id == "deep_research"
    # Raised from 8: multi-hop research needs headroom for search → read →
    # refine, especially when a small local model retries a missed query.
    assert DeepResearchAgent._default_max_turns == 12
    assert DeepResearchAgent._default_temperature == 0.3
    assert DeepResearchAgent._default_max_tokens == 4096


class TestExtractSources:
    """Citations must survive whichever retrieval tool produced them.

    ``_extract_sources`` originally parsed only ``knowledge_search`` output, so
    an answer researched from live web results carried no citations at all —
    the visible half of the Researcher fabrication problem.
    """

    @staticmethod
    def _web_result(content: str, **kw):
        from openjarvis.core.types import ToolResult

        return ToolResult(tool_name="web_search", content=content, **kw)

    def test_web_search_urls_are_collected(self) -> None:
        res = self._web_result(
            "### Bank Rate\n"
            "Source: https://www.bankofengland.co.uk/monetary-policy\n"
            "Summary: The current Bank Rate is 4%.\n\n---\n\n"
            "### Rate history\n"
            "Source: https://www.ons.gov.uk/economy\n"
            "Summary: Historic series."
        )
        sources = DeepResearchAgent._extract_sources([res])
        assert sources == [
            "https://www.bankofengland.co.uk/monetary-policy",
            "https://www.ons.gov.uk/economy",
        ]

    def test_url_fetch_mode_uses_metadata(self) -> None:
        """Fetch mode returns page text, so the url only exists in metadata."""
        res = self._web_result(
            "Full page text with no Source: line.",
            metadata={"url": "https://example.gov.uk/report", "mode": "fetch"},
        )
        assert DeepResearchAgent._extract_sources([res]) == [
            "https://example.gov.uk/report"
        ]

    def test_duplicates_collapse_across_tools(self) -> None:
        a = self._web_result("### A\nSource: https://a.gov.uk\nSummary: x")
        b = self._web_result("### A again\nSource: https://a.gov.uk\nSummary: y")
        assert DeepResearchAgent._extract_sources([a, b]) == ["https://a.gov.uk"]

    def test_failed_and_irrelevant_results_are_ignored(self) -> None:
        from openjarvis.core.types import ToolResult

        failed = self._web_result(
            "Source: https://never-cite-me.example", success=False
        )
        other = ToolResult(tool_name="think", content="Source: https://nope.example")
        assert DeepResearchAgent._extract_sources([failed, other]) == []

    def test_knowledge_search_still_parsed(self) -> None:
        """The original behaviour must not regress."""
        from openjarvis.core.types import ToolResult

        res = ToolResult(
            tool_name="knowledge_search",
            content="**Result 1:** [note] Q3 planning -- Jaiydaan\nbody text",
        )
        assert DeepResearchAgent._extract_sources([res]) == [
            "[note] Q3 planning -- Jaiydaan"
        ]

    def test_local_override_has_no_thinking_toggle(self) -> None:
        """Our Researcher override must not carry ``/no_think``.

        Upstream's built-in prompt keeps it for Qwen compatibility (see
        ``test_deep_research_prompt.py``) and is left alone. The generated
        override is ours, and ``/no_think`` disables reasoning on Qwen3 —
        the opposite of what multi-step tool use needs.
        """
        prompt_script = (
            Path(__file__).resolve().parents[2]
            / "scripts"
            / "write_researcher_prompt.py"
        )
        if not prompt_script.exists():  # pragma: no cover - fork-only script
            pytest.skip("write_researcher_prompt.py not present")
        body = prompt_script.read_text(encoding="utf-8")
        prompt_literal = body.split('PROMPT = f"""', 1)[1]
        assert "/no_think" not in prompt_literal
