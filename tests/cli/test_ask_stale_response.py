"""Regression test: ``jarvis agents ask`` must not present a stale prior
answer as if it were the response to the question just asked.

Root cause (traced live via ``jarvis agents ask Researcher "Search the web
for the current version number of Node.js LTS and cite the source."``):
when the tick triggered by ``ask()`` exhausts its retries and fails (e.g. the
inference engine returns HTTP 429 on every attempt), ``AgentExecutor``
correctly sets the agent's status to ``"error"`` and writes an
``"ERROR: ..."`` detail into ``summary_memory`` -- but it does NOT create a
new ``agent_to_user`` message, since ``store_agent_response`` is only called
on the success path of ``_finalize_tick``.

``ask()``, however, unconditionally grabs the newest ``agent_to_user``
message via ``list_messages`` and prints it as "the" answer, with no check
that the tick actually succeeded or that the message is new. When a tick
fails, this silently redisplays whatever the agent's last *successful*
answer happened to be -- observed live as a Node.js version question
answering with an old, unrelated summary of the user's personal financial
vault notes, no indication anything went wrong.
"""

from __future__ import annotations

from click.testing import CliRunner

from openjarvis.cli import cli

STALE_CONTENT = (
    "Based on your vault searches, it appears you have made several key "
    "decisions regarding financial independence."
)


class _FakeManager:
    """Stands in for AgentManager: one agent, currently in 'error' status,
    with a stale agent_to_user message left over from an earlier, unrelated
    successful tick."""

    def __init__(self) -> None:
        self.agent = {
            "id": "agent123",
            "name": "Researcher",
            "agent_type": "deep_research",
            "status": "error",
            "summary_memory": (
                "ERROR: lmstudio engine at http://localhost:3001 returned "
                'HTTP 429: {"error":{"message":"All models exhausted"}}'
            ),
        }
        self.sent: list[tuple[str, str, str]] = []
        self._messages = [
            {
                "id": "m1",
                "direction": "agent_to_user",
                "content": STALE_CONTENT,
                "created_at": 1000.0,
            },
        ]

    def get_agent(self, agent_id):
        if agent_id == self.agent["id"]:
            return dict(self.agent)
        return None

    def list_agents(self, include_archived=False):
        return [dict(self.agent)]

    def send_message(self, agent_id, content, mode="queued"):
        self.sent.append((agent_id, content, mode))
        return {"id": "msgnew", "status": "pending"}

    def list_messages(self, agent_id, limit=50):
        return list(self._messages)


class _FakeExecutor:
    """Simulates a tick that exhausted retries and failed: no new
    agent_to_user message is produced, agent status stays 'error'."""

    _bus = None
    _confirm_callback = None

    def execute_tick(self, agent_id, **kwargs):
        return None


def test_ask_does_not_show_stale_answer_when_tick_fails(monkeypatch):
    fake_manager = _FakeManager()
    fake_executor = _FakeExecutor()

    monkeypatch.setattr("openjarvis.cli.agent_cmd._get_manager", lambda: fake_manager)
    monkeypatch.setattr(
        "openjarvis.cli.agent_cmd._get_scheduler_and_executor",
        lambda system=None: (None, fake_executor, None),
    )

    result = CliRunner().invoke(
        cli,
        [
            "agents",
            "ask",
            "agent123",
            "Search the web for the current version number of Node.js LTS "
            "and cite the source.",
        ],
    )

    assert result.exception is None, result.output

    # The stale, unrelated response must never be presented as the answer.
    assert STALE_CONTENT not in result.output, (
        "ask() displayed a stale prior agent_to_user message as if it were "
        f"the answer to the current question. Output:\n{result.output}"
    )

    # The failure must be surfaced to the user in some form instead.
    assert "error" in result.output.lower() or "fail" in result.output.lower(), (
        f"ask() gave no indication the tick failed. Output:\n{result.output}"
    )
