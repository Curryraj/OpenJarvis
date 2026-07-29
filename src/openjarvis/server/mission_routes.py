"""FastAPI routes for missions.

A mission is one objective, the agents on it, and what came back. Running one
deliberately reuses the machinery that already exists: the lead agent is given
the objective through the normal message flow, and ``delegate_to_agent`` does
the fan-out it already does. These routes record the work; they do not
re-implement orchestration.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

logger = logging.getLogger(__name__)


class CreateMissionRequest(BaseModel):
    objective: str
    agent_ids: Optional[list[str]] = None


class AssignAgentRequest(BaseModel):
    agent_id: str
    role: str = ""


class UpdateMissionRequest(BaseModel):
    status: Optional[str] = None
    progress: Optional[float] = None


class AddFindingRequest(BaseModel):
    agent_id: str
    content: str


def _delegation_edges(manager, limit: int = 200) -> list[dict]:
    """Derive who delegated to whom from recorded tool calls.

    Not stored a second time: ``delegate_to_agent`` calls are already persisted
    on the delegating agent's response, and a duplicate table would eventually
    disagree with them. The mission ring draws a connector only where one of
    these exists, so this is the difference between a graph and a decoration.

    Tool arguments are model-authored text, so a malformed blob is skipped
    rather than allowed to fail the request.
    """
    agents = manager.list_agents()
    by_name = {a["name"]: a["id"] for a in agents}

    edges: list[dict] = []
    for agent in agents:
        for message in manager.list_messages(agent["id"], limit=limit):
            for call in message.get("tool_calls") or []:
                if call.get("tool") != "delegate_to_agent":
                    continue
                raw = call.get("arguments")
                try:
                    args = raw if isinstance(raw, dict) else json.loads(raw or "{}")
                except (ValueError, TypeError):
                    continue
                target = str(args.get("agent_name") or "").strip()
                if not target:
                    continue
                edges.append(
                    {
                        "from_agent_id": agent["id"],
                        "from_name": agent["name"],
                        # A delegation to a since-deleted agent is still real
                        # history, so the name survives even without an id.
                        "to_agent_id": by_name.get(target),
                        "to_name": target,
                        "task": str(args.get("task") or ""),
                        "success": bool(call.get("success")),
                        "at": message.get("created_at"),
                    }
                )
    edges.sort(key=lambda e: e["at"] or 0, reverse=True)
    return edges


def create_mission_router(manager) -> APIRouter:
    """Create the mission router bound to an :class:`AgentManager`."""
    router = APIRouter(tags=["missions"])

    @router.get("/v1/delegations")
    def list_delegations(limit: int = 50):
        return {"delegations": _delegation_edges(manager)[:limit]}

    def _require(mission_id: str):
        mission = manager.get_mission(mission_id)
        if mission is None:
            raise HTTPException(status_code=404, detail="Mission not found")
        return mission

    @router.get("/v1/missions")
    def list_missions(limit: int = 50):
        return {"missions": manager.list_missions(limit=limit)}

    @router.post("/v1/missions")
    def create_mission(req: CreateMissionRequest):
        objective = req.objective.strip()
        if not objective:
            # An empty objective produces a mission nobody can act on, and the
            # composer is the only caller — reject rather than store a blank.
            raise HTTPException(status_code=422, detail="Objective is required")
        mission = manager.create_mission(objective)
        for agent_id in req.agent_ids or []:
            if manager.get_agent(agent_id) is None:
                raise HTTPException(
                    status_code=404, detail=f"Unknown agent: {agent_id}"
                )
            manager.assign_agent(mission["id"], agent_id)
        return manager.get_mission(mission["id"])

    @router.get("/v1/missions/{mission_id}")
    def get_mission(mission_id: str):
        return _require(mission_id)

    @router.patch("/v1/missions/{mission_id}")
    def update_mission(mission_id: str, req: UpdateMissionRequest):
        _require(mission_id)
        return manager.update_mission(
            mission_id, status=req.status, progress=req.progress
        )

    @router.post("/v1/missions/{mission_id}/agents")
    def assign_agent(mission_id: str, req: AssignAgentRequest):
        _require(mission_id)
        if manager.get_agent(req.agent_id) is None:
            raise HTTPException(status_code=404, detail="Agent not found")
        return manager.assign_agent(mission_id, req.agent_id, role=req.role)

    @router.post("/v1/missions/{mission_id}/findings")
    def add_finding(mission_id: str, req: AddFindingRequest):
        _require(mission_id)
        manager.add_finding(mission_id, req.agent_id, req.content)
        return _require(mission_id)

    @router.post("/v1/missions/{mission_id}/run")
    def run_mission(mission_id: str, request: Request):
        """Hand the objective to the mission's lead agent and run it.

        The lead is the first agent assigned. Queueing the message alone is not
        enough — ``send_message`` only records it, and the objective would sit
        pending forever. ``start_immediate_tick`` is the same function the
        cockpit's message route uses, so the tick records its tool calls and
        learning-log entries exactly as any other run does.
        """
        mission = _require(mission_id)
        agents = mission.get("agents") or []
        if not agents:
            raise HTTPException(
                status_code=409,
                detail="Assign at least one agent before running the mission",
            )
        lead_id = agents[0]["agent_id"]
        manager.send_message(lead_id, mission["objective"], mode="immediate")
        manager.update_mission(mission_id, status="running")

        from openjarvis.server.agent_manager_routes import start_immediate_tick

        start_immediate_tick(manager, lead_id, request.app.state)
        logger.info(
            "Mission %s started; objective handed to agent %s", mission_id, lead_id
        )
        return _require(mission_id)

    return router


__all__ = ["create_mission_router"]
