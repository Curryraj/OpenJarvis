"""Tests for the mission API.

The routes record a mission and hand its objective to the lead agent through
the existing message flow. They deliberately do not orchestrate — that is
``delegate_to_agent``'s job — so these cover the recording and the handoff.
"""

from __future__ import annotations

import pytest

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    HAS_FASTAPI = True
except ImportError:  # pragma: no cover - exercised only on installs without it
    HAS_FASTAPI = False

pytestmark = pytest.mark.skipif(not HAS_FASTAPI, reason="fastapi not installed")


@pytest.fixture
def client(tmp_path):
    from openjarvis.agents.manager import AgentManager
    from openjarvis.server.mission_routes import create_mission_router

    manager = AgentManager(db_path=str(tmp_path / "agents.db"))
    app = FastAPI()
    app.include_router(create_mission_router(manager))
    test_client = TestClient(app)
    test_client.manager = manager  # type: ignore[attr-defined]
    return test_client


@pytest.fixture
def agent_id(client):
    return client.manager.create_agent("Researcher", agent_type="deep_research")["id"]


class TestCreate:
    def test_creates_a_mission(self, client) -> None:
        r = client.post("/v1/missions", json={"objective": "Index my vault"})
        assert r.status_code == 200
        assert r.json()["objective"] == "Index my vault"
        assert r.json()["status"] == "idle"

    def test_can_assign_agents_at_creation(self, client, agent_id) -> None:
        r = client.post(
            "/v1/missions",
            json={"objective": "Index my vault", "agent_ids": [agent_id]},
        )
        assert [a["agent_id"] for a in r.json()["agents"]] == [agent_id]

    def test_blank_objective_is_rejected(self, client) -> None:
        """A blank objective makes a mission nobody can act on."""
        assert client.post("/v1/missions", json={"objective": "   "}).status_code == 422

    def test_unknown_agent_is_rejected(self, client) -> None:
        r = client.post("/v1/missions", json={"objective": "x", "agent_ids": ["nope"]})
        assert r.status_code == 404


class TestReadAndUpdate:
    def test_missing_mission_is_404(self, client) -> None:
        assert client.get("/v1/missions/nope").status_code == 404

    def test_list_returns_created_missions(self, client) -> None:
        client.post("/v1/missions", json={"objective": "one"})
        assert len(client.get("/v1/missions").json()["missions"]) == 1

    def test_progress_and_status_update(self, client) -> None:
        mid = client.post("/v1/missions", json={"objective": "x"}).json()["id"]
        r = client.patch(
            f"/v1/missions/{mid}", json={"status": "running", "progress": 0.5}
        )
        assert r.json()["status"] == "running"
        assert r.json()["progress"] == pytest.approx(0.5)

    def test_findings_accumulate(self, client, agent_id) -> None:
        mid = client.post("/v1/missions", json={"objective": "x"}).json()["id"]
        client.post(
            f"/v1/missions/{mid}/findings",
            json={"agent_id": agent_id, "content": "1,629 chunks"},
        )
        assert (
            client.get(f"/v1/missions/{mid}").json()["findings"][0]["content"]
            == "1,629 chunks"
        )


class TestRun:
    def test_running_without_agents_is_refused(self, client) -> None:
        """Running with nobody assigned would silently do nothing."""
        mid = client.post("/v1/missions", json={"objective": "x"}).json()["id"]
        r = client.post(f"/v1/missions/{mid}/run")
        assert r.status_code == 409
        assert "agent" in r.json()["detail"].lower()

    def test_running_queues_the_objective_and_starts_a_tick(
        self, client, agent_id, monkeypatch
    ) -> None:
        """Queueing alone is not enough — send_message only records.

        The real tick is patched out: it spawns a thread that would run an
        agent against an engine this test has no business standing up. What
        matters here is that the objective reaches the agent *and* something
        is asked to run it.
        """
        started: list = []
        monkeypatch.setattr(
            "openjarvis.server.agent_manager_routes.start_immediate_tick",
            lambda manager, agent, state: started.append(agent),
        )

        mid = client.post(
            "/v1/missions",
            json={"objective": "Index my vault", "agent_ids": [agent_id]},
        ).json()["id"]

        r = client.post(f"/v1/missions/{mid}/run")
        assert r.status_code == 200
        assert r.json()["status"] == "running"

        messages = client.manager.list_messages(agent_id)
        assert any(
            m["direction"] == "user_to_agent" and m["content"] == "Index my vault"
            for m in messages
        ), "the objective never reached the agent"
        assert started == [agent_id], "no tick was started for the lead agent"
