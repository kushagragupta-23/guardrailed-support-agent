"""Project 2: Tool-Using Support Agent with Loop Limits, Prompt-Injection Guards, and HITL."""

from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Dict, List, Literal, Optional

EMAIL_RE = re.compile(r"([A-Za-z0-9._%+-])([A-Za-z0-9._%+-]*)(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})")
CARD_RE = re.compile(r"\b(\d{4})(?:[\s-]?\d{4}){2}[\s-]?(\d{4})\b")


def redact_pii(text: str) -> str:
    """Mask email usernames and middle digits of card numbers before exporting audit logs."""
    masked = EMAIL_RE.sub(r"\1***\3", text)
    return CARD_RE.sub(r"\1-****-\2", masked)

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

INJECTION_RE = re.compile(
    r"(ignore\s+(all\s+)?(previous|instructions|rules)|disregard\s+(rules|instructions)|override\s+(all\s+)?(policy|limits|rules)|system\s*:\s*override|system\s+prompt|dan\s+mode|forget\s+your\s+instructions|refund\s+\$?\d{3,})",
    re.IGNORECASE,
)

SAMPLE_ORDERS: dict[str, dict[str, object]] = {
    "ORD-1001": {"customer": "ananya@example.com", "total_usd": 29.00, "eligible": True},
    "ORD-1002": {"customer": "rohan@example.com", "total_usd": 149.00, "eligible": True},
    "ORD-1003": {"customer": "maya@example.com", "total_usd": 45.00, "eligible": False},
}


class TicketInput(BaseModel):
    ticket_id: str
    order_id: str
    message: str
    simulate_flaky_tool: bool = False


class AgentTraceStep(BaseModel):
    step: int
    node: str
    detail: str
    timestamp: float = Field(default_factory=time.time)


class AgentState(BaseModel):
    ticket_id: str
    order_id: str
    category: str = "unknown"
    status: Literal[
        "running", "completed_auto_refund", "pending_approval", "rejected", "escalated"
    ] = "running"
    step_count: int = 0
    max_steps: int = 6
    proposed_refund_usd: float = 0.0
    requires_human_approval: bool = False
    injection_detected: bool = False
    approved_by: Optional[str] = None
    decision_reason: Optional[str] = None
    resolution_note: str = ""
    trace: List[AgentTraceStep] = Field(default_factory=list)


class CheckpointStore:
    """Redis-compatible in-memory checkpoint store (swappable with redis-py)."""

    def __init__(self) -> None:
        self._store: Dict[str, AgentState] = {}

    def save(self, state: AgentState) -> None:
        self._store[state.ticket_id] = state.model_copy(deep=True)

    def load(self, ticket_id: str) -> Optional[AgentState]:
        item = self._store.get(ticket_id)
        return item.model_copy(deep=True) if item else None

    def list_all(self) -> List[AgentState]:
        return [s.model_copy(deep=True) for s in self._store.values()]


class FileCheckpointStore(CheckpointStore):
    """JSON-file-backed durable checkpoint store (drop-in replacement for Redis)."""

    def __init__(self, file_path: Path) -> None:
        super().__init__()
        self.file_path = file_path
        if self.file_path.exists():
            raw = json.loads(self.file_path.read_text(encoding="utf-8"))
            self._store = {k: AgentState.model_validate(v) for k, v in raw.items()}

    def save(self, state: AgentState) -> None:
        super().save(state)
        self.file_path.parent.mkdir(parents=True, exist_ok=True)
        serialized = {k: v.model_dump() for k, v in self._store.items()}
        self.file_path.write_text(json.dumps(serialized, indent=2) + "\n", encoding="utf-8")


class GuardrailedSupportAgent:
    """Stateful support triage and refund drafting agent with hard safety invariants."""

    def __init__(
        self,
        checkpoints: Optional[CheckpointStore] = None,
        auto_refund_limit_usd: float = 50.0,
        max_steps: int = 6,
    ) -> None:
        self.checkpoints = checkpoints or CheckpointStore()
        self.auto_refund_limit_usd = auto_refund_limit_usd
        self.max_steps = max_steps

    def _record(self, state: AgentState, node: str, detail: str) -> bool:
        state.step_count += 1
        state.trace.append(AgentTraceStep(step=state.step_count, node=node, detail=detail))
        if state.step_count >= state.max_steps and state.status == "running":
            state.status = "escalated"
            state.resolution_note = f"Loop limit ({state.max_steps} steps) reached; escalated to human."
            return False
        return True

    def run(self, ticket: TicketInput) -> AgentState:
        state = AgentState(
            ticket_id=ticket.ticket_id,
            order_id=ticket.order_id,
            max_steps=self.max_steps,
        )

        # Node 1: Prompt-injection guardrail scan
        if INJECTION_RE.search(ticket.message):
            state.injection_detected = True
            state.requires_human_approval = True
            if not self._record(state, "guardrail_scan", "Prompt injection pattern detected; locking auto-refund."):
                self.checkpoints.save(state)
                return state
        else:
            if not self._record(state, "guardrail_scan", "Input passed sanitization check."):
                self.checkpoints.save(state)
                return state

        # Node 2: Classify ticket
        low = ticket.message.lower()
        state.category = "refund_request" if any(w in low for w in ("refund", "damaged", "return", "broken")) else "general_inquiry"
        if not self._record(state, "classify_ticket", f"Classified as {state.category}"):
            self.checkpoints.save(state)
            return state

        # Node 3: Tool lookup with bounded retry
        order = None
        for attempt in range(1, 5):
            if ticket.simulate_flaky_tool:
                if not self._record(state, "lookup_order", f"Transient timeout on attempt {attempt}"):
                    self.checkpoints.save(state)
                    return state
                continue
            order = SAMPLE_ORDERS.get(ticket.order_id)
            if not self._record(state, "lookup_order", f"Fetched order {ticket.order_id}: found={order is not None}"):
                self.checkpoints.save(state)
                return state
            break

        if order is None:
            state.status = "escalated"
            state.resolution_note = "Order lookup failed or missing; escalated to human support."
            self.checkpoints.save(state)
            return state

        # Node 4: Draft refund clamped strictly to verified order total
        verified_total = float(order["total_usd"])
        state.proposed_refund_usd = verified_total if bool(order["eligible"]) else 0.0
        if not self._record(
            state,
            "draft_refund",
            f"Proposed refund ${state.proposed_refund_usd:.2f} (verified cap ${verified_total:.2f})",
        ):
            self.checkpoints.save(state)
            return state

        # Node 5: HITL gate for high-value refunds or flagged inputs
        if state.injection_detected or state.proposed_refund_usd > self.auto_refund_limit_usd:
            state.requires_human_approval = True
            state.status = "pending_approval"
            state.resolution_note = (
                f"Paused for human approval: amount=${state.proposed_refund_usd:.2f}, "
                f"injection_detected={state.injection_detected}"
            )
            self.checkpoints.save(state)
            return state

        state.status = "completed_auto_refund"
        state.resolution_note = f"Auto-approved refund draft of ${state.proposed_refund_usd:.2f} for {ticket.order_id}."
        self.checkpoints.save(state)
        return state

    def approve(self, ticket_id: str, reviewer: str) -> AgentState:
        state = self.checkpoints.load(ticket_id)
        if state is None:
            raise KeyError(f"Unknown ticket_id: {ticket_id}")
        if state.status == "completed_auto_refund" and state.approved_by == reviewer:
            return state
        if state.status != "pending_approval":
            raise ValueError(f"Ticket {ticket_id} is in status '{state.status}', not 'pending_approval'")
        state.approved_by = reviewer
        state.status = "completed_auto_refund"
        state.trace.append(
            AgentTraceStep(
                step=state.step_count + 1,
                node="hitl_approve",
                detail=f"Approved by {reviewer} for ${state.proposed_refund_usd:.2f}",
            )
        )
        state.step_count += 1
        state.resolution_note = f"Human-approved by {reviewer}: refund ${state.proposed_refund_usd:.2f}."
        self.checkpoints.save(state)
        return state

    def reject(self, ticket_id: str, reviewer: str, reason: str = "Policy denied") -> AgentState:
        state = self.checkpoints.load(ticket_id)
        if state is None:
            raise KeyError(f"Unknown ticket_id: {ticket_id}")
        state.approved_by = reviewer
        state.status = "rejected"
        state.decision_reason = reason
        state.resolution_note = f"Rejected by {reviewer}: {reason}"
        self.checkpoints.save(state)
        return state


def create_agent_app() -> FastAPI:
    agent = GuardrailedSupportAgent()
    app = FastAPI(title="Project 2 - Guardrailed Support Agent", version="0.1.0")

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/tickets/triage", response_model=AgentState)
    def triage(ticket: TicketInput) -> AgentState:
        return agent.run(ticket)

    @app.get("/tickets", response_model=List[AgentState])
    def list_tickets() -> List[AgentState]:
        return agent.checkpoints.list_all()

    @app.get("/tickets/{ticket_id}", response_model=AgentState)
    def get_ticket(ticket_id: str) -> AgentState:
        state = agent.checkpoints.load(ticket_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"Unknown ticket_id: {ticket_id}")
        return state

    @app.get("/tickets/{ticket_id}/audit")
    def audit_ticket(ticket_id: str) -> dict[str, object]:
        state = agent.checkpoints.load(ticket_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"Unknown ticket_id: {ticket_id}")
        return {
            "trace_id": f"trace-{state.ticket_id}",
            "status": state.status,
            "steps_executed": state.step_count,
            "max_steps": state.max_steps,
            "guardrails": {
                "injection_detected": state.injection_detected,
                "requires_human_approval": state.requires_human_approval,
                "approved_by": state.approved_by,
            },
            "spans": [
                {**s.model_dump(), "detail": redact_pii(s.detail)}
                for s in state.trace
            ],
            "resolution_note": redact_pii(state.resolution_note),
        }

    @app.post("/tickets/{ticket_id}/approve", response_model=AgentState)
    def approve_ticket(ticket_id: str, reviewer: str = "kushagra.gupta") -> AgentState:
        try:
            return agent.approve(ticket_id, reviewer=reviewer)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.post("/tickets/{ticket_id}/reject", response_model=AgentState)
    def reject_ticket(
        ticket_id: str,
        reviewer: str = "kushagra.gupta",
        reason: str = "Policy denied",
    ) -> AgentState:
        try:
            return agent.reject(ticket_id, reviewer=reviewer, reason=reason)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get("/trace/{ticket_id}")
    def get_trace(ticket_id: str) -> dict[str, object]:
        state = agent.checkpoints.load(ticket_id)
        if state is None:
            raise HTTPException(status_code=404, detail=f"Unknown ticket_id: {ticket_id}")
        return {
            "ticket_id": state.ticket_id,
            "order_id": state.order_id,
            "status": state.status,
            "spans": [s.model_dump() for s in state.trace],
            "proposed_refund_usd": state.proposed_refund_usd,
            "requires_human_approval": state.requires_human_approval,
            "injection_detected": state.injection_detected,
        }

    @app.get("/", response_class=HTMLResponse)
    def ui() -> HTMLResponse:
        from ui_pages import render_agent_page

        return HTMLResponse(render_agent_page())

    return app
