"""Tests for the serve.py helpers that wire memory tools into the default
in-process chat agent (the plain web cockpit "Chat" page, backed by
``request.app.state.agent`` / ``/v1/chat/completions``).

Regression for: a fact captured via the auto-fact service (memory_facts.jsonl)
was never retrievable from a fresh conversation because (1) the primary
agent's tool-instantiation loop never injected a backend into memory_* tool
instances, and (2) the model was never told a memory_search tool existed
worth calling. See ``_inject_memory_backend`` / ``_system_prompt_with_memory_hint``
in ``openjarvis.cli.serve`` for the fix and full rationale.
"""

from __future__ import annotations

from openjarvis.cli.serve import (
    _inject_memory_backend,
    _system_prompt_with_memory_hint,
)
from openjarvis.tools._stubs import BaseTool, ToolSpec


class _FakeMemoryTool(BaseTool):
    """Stands in for MemorySearchTool/MemoryRetrieveTool/etc. — anything
    whose spec name starts with ``memory_`` and stores its backend on
    ``_backend``, matching the real storage_tools.py tools' shape."""

    def __init__(self, name: str = "memory_search", backend=None) -> None:
        self._name = name
        self._backend = backend

    @property
    def spec(self) -> ToolSpec:
        return ToolSpec(name=self._name, description="", parameters={})

    def execute(self, **_):  # type: ignore[override]
        return None


class _FakeNonMemoryTool(BaseTool):
    """A tool with no ``_backend`` attribute at all — must be left alone."""

    spec = ToolSpec(name="think", description="", parameters={})

    def execute(self, **_):  # type: ignore[override]
        return None


class TestInjectMemoryBackend:
    def test_wires_backend_into_memory_tool(self):
        tool = _FakeMemoryTool()
        backend = object()

        _inject_memory_backend([tool], backend)

        assert tool._backend is backend

    def test_wires_backend_into_retrieval_named_tool(self):
        tool = _FakeMemoryTool(name="retrieval")
        backend = object()

        _inject_memory_backend([tool], backend)

        assert tool._backend is backend

    def test_none_backend_is_still_assigned(self):
        """Calling with memory_backend=None must not raise, and explicitly
        sets _backend=None (matches pre-fix behaviour when no backend is
        configured at all — tools then report 'No memory backend
        configured', which is correct, not a crash)."""
        tool = _FakeMemoryTool(backend="stale-value-should-be-cleared")

        _inject_memory_backend([tool], None)

        assert tool._backend is None

    def test_tool_without_backend_attribute_is_untouched(self):
        tool = _FakeNonMemoryTool()

        _inject_memory_backend([tool], object())  # must not raise

        assert not hasattr(tool, "_backend")

    def test_empty_tool_list_is_a_noop(self):
        _inject_memory_backend([], object())  # must not raise


class TestSystemPromptWithMemoryHint:
    def test_returns_none_when_no_memory_tool_present(self):
        tools = [_FakeNonMemoryTool()]

        result = _system_prompt_with_memory_hint("base identity prompt", tools)

        assert result is None

    def test_returns_none_for_empty_tool_list(self):
        assert _system_prompt_with_memory_hint("base identity prompt", []) is None

    def test_appends_hint_when_memory_search_present(self):
        tools = [_FakeMemoryTool(name="memory_search")]

        result = _system_prompt_with_memory_hint("base identity prompt", tools)

        assert result is not None
        assert result.startswith("base identity prompt")
        assert "memory_search" in result

    def test_appends_hint_when_memory_retrieve_present(self):
        tools = [_FakeMemoryTool(name="memory_retrieve")]

        result = _system_prompt_with_memory_hint("base identity prompt", tools)

        assert result is not None
        assert "memory_search" in result  # hint names the on-demand tool

    def test_handles_empty_base_prompt(self):
        tools = [_FakeMemoryTool(name="memory_search")]

        result = _system_prompt_with_memory_hint("", tools)

        assert result is not None
        assert "memory_search" in result
