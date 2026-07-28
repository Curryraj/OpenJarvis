"""Tests for the task fields the reference-1 table needs.

The columns (mission_id, parent_id, priority, seq) arrived by migration but
were neither settable nor returned — stored and invisible, which is the same
failure shape as config["tools"] being recorded and never read.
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


class TestTaskFields:
    def test_defaults_are_returned(self, mgr, agent) -> None:
        task = mgr.create_task(agent["id"], "Index the vault")
        assert task["priority"] == "medium"
        assert task["parent_id"] is None
        assert task["mission_id"] is None

    def test_priority_and_mission_round_trip(self, mgr, agent) -> None:
        mission = mgr.create_mission("Index my vault")
        task = mgr.create_task(
            agent["id"], "Index the vault", priority="high", mission_id=mission["id"]
        )
        assert task["priority"] == "high"
        assert task["mission_id"] == mission["id"]

    def test_seq_numbers_tasks_per_agent(self, mgr, agent) -> None:
        """The TSK-n label has to be stable and per-agent, not a global count."""
        first = mgr.create_task(agent["id"], "one")
        second = mgr.create_task(agent["id"], "two")
        assert first["seq"] == 1
        assert second["seq"] == 2

        other = mgr.create_agent("Coder", agent_type="orchestrator")
        assert mgr.create_task(other["id"], "theirs")["seq"] == 1

    def test_subtasks_carry_no_seq_of_their_own(self, mgr, agent) -> None:
        """Reference 1 numbers parents only; sub-rows are indented, unnumbered."""
        parent = mgr.create_task(agent["id"], "Build UI mockups")
        child = mgr.create_task(
            agent["id"], "Responsive homepage", parent_id=parent["id"]
        )
        assert child["parent_id"] == parent["id"]
        assert child["seq"] is None

    def test_priority_is_updatable(self, mgr, agent) -> None:
        task = mgr.create_task(agent["id"], "one")
        updated = mgr.update_task(task["id"], priority="low")
        assert updated["priority"] == "low"


class TestListing:
    def test_tasks_can_be_filtered_by_mission(self, mgr, agent) -> None:
        mission = mgr.create_mission("Index my vault")
        mgr.create_task(agent["id"], "in the mission", mission_id=mission["id"])
        mgr.create_task(agent["id"], "unrelated")

        scoped = mgr.list_tasks(agent["id"], mission_id=mission["id"])
        assert [t["description"] for t in scoped] == ["in the mission"]

    def test_listing_without_a_filter_returns_everything(self, mgr, agent) -> None:
        mission = mgr.create_mission("Index my vault")
        mgr.create_task(agent["id"], "in the mission", mission_id=mission["id"])
        mgr.create_task(agent["id"], "unrelated")
        assert len(mgr.list_tasks(agent["id"])) == 2
