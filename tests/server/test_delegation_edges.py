"""Tests for derived delegation edges.

The mission ring draws a connector only where a real ``delegate_to_agent``
call exists — inventing edges would be the prettiest lie in the product. That
data already lives in ``agent_messages.tool_calls``; this derives it rather
than storing it a second time and letting the two disagree.
"""

from __future__ import annotations

import pytest

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    HAS_FASTAPI = True
except ImportError:  # pragma: no cover
    HAS_FASTAPI = False

pytestmark = pytest.mark.skipif(not HAS_FASTAPI, reason="fastapi not installed")


@pytest.fixture
def client(tmp_path):
    from openjarvis.agents.manager import AgentManager
    from openjarvis.server.mission_routes import create_mission_router

    manager = AgentManager(db_path=str(tmp_path / "agents.db"))
    app = FastAPI()
    app.include_router(create_mission_router(manager))
    c = TestClient(app)
    c.manager = manager  # type: ignore[attr-defined]
    return c


def _delegate(manager, from_agent_id: str, to_name: str, task: str) -> None:
    """Record a response carrying a delegate_to_agent call, as a real tick does."""
    manager.store_agent_response(
        from_agent_id,
        "done",
        tool_calls=[
            {
                "tool": "delegate_to_agent",
                "arguments": f'{{"agent_name": "{to_name}", "task": "{task}"}}',
                "result": "ok",
                "success": True,
                "latency": 1200.0,
            }
        ],
    )


class TestDelegationEdges:
    def test_no_delegations_means_no_edges(self, client) -> None:
        """Absence is the honest signal — the ring draws nothing."""
        client.manager.create_agent("CEO", agent_type="orchestrator")
        assert client.get("/v1/delegations").json()["delegations"] == []

    def test_a_real_delegation_becomes_an_edge(self, client) -> None:
        ceo = client.manager.create_agent("CEO", agent_type="orchestrator")
        client.manager.create_agent("Researcher", agent_type="deep_research")
        _delegate(client.manager, ceo["id"], "Researcher", "what did I decide?")

        edges = client.get("/v1/delegations").json()["delegations"]
        assert len(edges) == 1
        assert edges[0]["from_agent_id"] == ceo["id"]
        assert edges[0]["from_name"] == "CEO"
        assert edges[0]["to_name"] == "Researcher"
        assert edges[0]["task"] == "what did I decide?"

    def test_target_resolves_to_an_agent_id_when_the_name_is_known(
        self, client
    ) -> None:
        """The ring positions nodes by id, so a name alone cannot place an edge."""
        ceo = client.manager.create_agent("CEO", agent_type="orchestrator")
        researcher = client.manager.create_agent(
            "Researcher", agent_type="deep_research"
        )
        _delegate(client.manager, ceo["id"], "Researcher", "go")

        edge = client.get("/v1/delegations").json()["delegations"][0]
        assert edge["to_agent_id"] == researcher["id"]

    def test_an_unknown_target_still_reports_the_name(self, client) -> None:
        """A delegation to a deleted agent is real history; do not drop it."""
        ceo = client.manager.create_agent("CEO", agent_type="orchestrator")
        _delegate(client.manager, ceo["id"], "Ghost", "go")

        edge = client.get("/v1/delegations").json()["delegations"][0]
        assert edge["to_name"] == "Ghost"
        assert edge["to_agent_id"] is None

    def test_other_tool_calls_are_not_edges(self, client) -> None:
        ceo = client.manager.create_agent("CEO", agent_type="orchestrator")
        client.manager.store_agent_response(
            ceo["id"],
            "searched",
            tool_calls=[
                {
                    "tool": "knowledge_search",
                    "arguments": '{"query": "x"}',
                    "result": "",
                    "success": True,
                    "latency": 3.0,
                }
            ],
        )
        assert client.get("/v1/delegations").json()["delegations"] == []

    def test_malformed_arguments_do_not_break_the_endpoint(self, client) -> None:
        """Arguments are model-authored text; one bad blob must not 500."""
        ceo = client.manager.create_agent("CEO", agent_type="orchestrator")
        client.manager.store_agent_response(
            ceo["id"],
            "oops",
            tool_calls=[
                {
                    "tool": "delegate_to_agent",
                    "arguments": "not json at all",
                    "result": "",
                    "success": False,
                    "latency": 0.0,
                }
            ],
        )
        assert client.get("/v1/delegations").status_code == 200
