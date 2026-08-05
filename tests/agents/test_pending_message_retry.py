"""Regression test: a retried tick must not lose the user's pending message.

Root cause (traced live via ``jarvis agents ask Researcher "..."``):
``AgentExecutor._invoke_agent`` reads pending user_to_agent messages and marks
them 'delivered' *before* calling ``agent_instance.run()``. When that first
LLM call fails with a retryable error (e.g. a 429 rate limit) and
``_run_with_retries`` retries, the retry re-reads pending messages from the
DB -- but they were already marked delivered on attempt 1, so the retry sees
none and falls back to the stale summary-memory-only prompt. Any attempt
after the first therefore runs "blind": it has no idea what the user actually
asked, even though the tick as a whole eventually reports success.

This is not specific to deep_research -- ``_invoke_agent`` has no
agent-type branch around this logic, so every managed agent type is affected
whenever the first attempt of a tick fails transiently.
"""

from __future__ import annotations

from openjarvis.agents.executor import AgentExecutor
from openjarvis.agents.manager import AgentManager
from openjarvis.core.events import EventBus
from tests.agents.fake_engine import FakeEngine
from tests.agents.scenario_harness import FakeSystem


def _register_agent():
    from openjarvis.agents.monitor_operative import MonitorOperativeAgent
    from openjarvis.core.registry import AgentRegistry

    if not AgentRegistry.contains("monitor_operative"):
        AgentRegistry.register("monitor_operative")(MonitorOperativeAgent)


def test_retry_after_transient_failure_still_sees_pending_message(
    tmp_path, monkeypatch
):
    """A RetryableError on attempt 1 must not discard the user's question.

    Attempt 1's engine call raises a 429-flavored error (classified
    RetryableError by openjarvis.agents.errors.classify_error). Attempt 2
    must still see the original user message in the prompt sent to the
    engine -- today it does not, because the message was already marked
    delivered during attempt 1's (failed) invocation.
    """
    _register_agent()

    engine = FakeEngine(
        [
            {"raise": RuntimeError("HTTP 429: rate_limit_exceeded")},
            {"content": "final answer"},
        ]
    )
    system = FakeSystem(engine=engine)

    mgr = AgentManager(db_path=str(tmp_path / "test.db"))
    agent = mgr.create_agent(
        "test",
        agent_type="monitor_operative",
        config={
            "system_prompt": "You are a test agent.",
            "instruction": "Continue your assigned task.",
        },
    )
    mgr.send_message(
        agent["id"], "Search the web for Node.js LTS version.", mode="immediate"
    )

    executor = AgentExecutor(manager=mgr, event_bus=EventBus())
    executor.set_system(system)

    # No real sleeping between retries.
    monkeypatch.setattr("openjarvis.agents.executor.retry_delay", lambda attempt: 0)

    executor.execute_tick(agent["id"])

    # The tick must have retried (2 engine calls: fail, then succeed).
    assert engine.call_count == 2

    # The SECOND (successful) call is the one whose prompt actually reached
    # the model. It must still carry the user's real question.
    final_messages = engine.last_messages
    user_content = "\n".join(
        m.content for m in final_messages if m.role.value == "user"
    )
    assert "Search the web for Node.js LTS version" in user_content, (
        "the user's pending message was lost on retry after a transient "
        f"failure on attempt 1 -- prompt sent to the model was:\n{user_content!r}"
    )

    mgr.close()
