"""Tests for the mission layer in AgentManager.

A mission is one objective, the agents on it, and what came back. The shape
already existed implicitly in a CEO delegation chain; these cover naming it.
"""

from __future__ import annotations

import pytest

from openjarvis.agents.manager import AgentManager


@pytest.fixture
def mgr(tmp_path):
    return AgentManager(db_path=str(tmp_path / "agents.db"))


@pytest.fixture
def agent(mgr):
    return mgr.create_agent("Researcher", agent_type="deep_research")


class TestCreateAndList:
    def test_new_mission_starts_idle_with_no_progress(self, mgr) -> None:
        m = mgr.create_mission("Index my vault")
        assert m["objective"] == "Index my vault"
        assert m["status"] == "idle"
        assert m["progress"] == 0
        assert m["agents"] == []
        assert m["findings"] == []

    def test_missions_list_newest_first(self, mgr) -> None:
        mgr.create_mission("first")
        mgr.create_mission("second")
        assert [m["objective"] for m in mgr.list_missions()][0] == "second"

    def test_unknown_mission_is_none_not_an_error(self, mgr) -> None:
        assert mgr.get_mission("nope") is None


class TestAgents:
    def test_assigning_an_agent_puts_it_on_the_mission(self, mgr, agent) -> None:
        m = mgr.create_mission("Index my vault")
        result = mgr.assign_agent(m["id"], agent["id"], role="lead")
        assert [a["agent_id"] for a in result["agents"]] == [agent["id"]]
        assert result["agents"][0]["role"] == "lead"

    def test_reassigning_updates_the_role_rather_than_duplicating(
        self, mgr, agent
    ) -> None:
        m = mgr.create_mission("Index my vault")
        mgr.assign_agent(m["id"], agent["id"], role="lead")
        result = mgr.assign_agent(m["id"], agent["id"], role="support")
        assert len(result["agents"]) == 1
        assert result["agents"][0]["role"] == "support"


class TestFindings:
    def test_findings_come_back_in_order(self, mgr, agent) -> None:
        m = mgr.create_mission("Index my vault")
        mgr.add_finding(m["id"], agent["id"], "1,629 chunks indexed")
        mgr.add_finding(m["id"], agent["id"], "121 documents")
        contents = [f["content"] for f in mgr.get_mission(m["id"])["findings"]]
        assert contents == ["1,629 chunks indexed", "121 documents"]

    def test_adding_a_finding_touches_the_mission(self, mgr, agent) -> None:
        m = mgr.create_mission("Index my vault")
        before = m["updated_at"]
        mgr.add_finding(m["id"], agent["id"], "something")
        assert mgr.get_mission(m["id"])["updated_at"] >= before


class TestUpdate:
    def test_status_and_progress_update(self, mgr) -> None:
        m = mgr.create_mission("Index my vault")
        updated = mgr.update_mission(m["id"], status="running", progress=0.68)
        assert updated["status"] == "running"
        assert updated["progress"] == pytest.approx(0.68)

    def test_progress_is_clamped_not_rejected(self, mgr) -> None:
        """A caller reporting 1.2 means "done" — losing the status change
        travelling with it would be worse than clamping."""
        m = mgr.create_mission("Index my vault")
        assert mgr.update_mission(m["id"], progress=1.2)["progress"] == 1.0
        assert mgr.update_mission(m["id"], progress=-5)["progress"] == 0.0

    def test_empty_update_is_a_no_op_not_a_crash(self, mgr) -> None:
        m = mgr.create_mission("Index my vault")
        assert mgr.update_mission(m["id"])["objective"] == "Index my vault"


class TestPersistence:
    def test_missions_survive_a_new_manager_on_the_same_db(self, tmp_path) -> None:
        db = str(tmp_path / "agents.db")
        first = AgentManager(db_path=db)
        agent = first.create_agent("Researcher", agent_type="deep_research")
        m = first.create_mission("Index my vault")
        first.assign_agent(m["id"], agent["id"], role="lead")
        first.add_finding(m["id"], agent["id"], "1,629 chunks")

        reopened = AgentManager(db_path=db).get_mission(m["id"])
        assert reopened["objective"] == "Index my vault"
        assert len(reopened["agents"]) == 1
        assert len(reopened["findings"]) == 1

    def test_existing_db_gains_the_new_task_columns(self, tmp_path) -> None:
        """The task columns arrive by migration, so a database created before
        this change must pick them up rather than fail to open."""
        db = str(tmp_path / "agents.db")
        AgentManager(db_path=db)
        mgr = AgentManager(db_path=db)
        cols = {r[1] for r in mgr._conn.execute("PRAGMA table_info(agent_tasks)")}
        assert {"mission_id", "parent_id", "priority", "seq"} <= cols
