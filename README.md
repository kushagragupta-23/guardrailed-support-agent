---
title: Guardrailed Support Agent With HITL
emoji: 🛡️
colorFrom: amber
colorTo: red
sdk: docker
app_port: 7860
license: mit
pinned: false
---

# Tool-Using Support Agent With Guardrails & HITL

![License: MIT](https://img.shields.io/badge/License-MIT-green.svg)
![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-blue.svg)
![FastAPI](https://img.shields.io/badge/FastAPI-0.115%2B-009688.svg)
![Tests](https://img.shields.io/badge/Pytest-Passing-brightgreen.svg)
![Hugging Face Spaces](https://img.shields.io/badge/HF%20Spaces-Docker%207860-yellow.svg)

![Overview Banner](assets/overview-banner.png)

> **TL;DR:** An open-source stateful **Support Triage & Refund Agent** engineered for production safety—featuring **hard loop limits (`max_steps=6`)**, **prompt-injection detection + order-total clamping**, **Human-in-the-Loop (HITL) checkpoint pause/resume** for refunds `>$50`, structured **audit trace spans**, and documented incident postmortems ([FAILURE_LOG.md](FAILURE_LOG.md)).

---

## Live Demo & Embedded Video

![Live Demo Walkthrough](assets/demo.gif)

<video src="assets/demo.mp4" controls muted playsinline width="100%"></video>

> [Watch / Download Full HD Demo Video (MP4)](assets/demo.mp4)

### Screenshots Gallery
| Guardrails & HITL Playground | Prompt Injection Blocked (`$9999` → `$29`) |
|---|---|
| ![Web UI](assets/ss-home.png) | ![Prompt Injection](assets/ss-demo-run.png) |
| **HITL Approved Checkpoint** | **OpenAPI Endpoints (`/docs`)** |
| ![HITL Approved](assets/ss-benchmark.png) | ![OpenAPI](assets/ss-swagger-api.png) |

---

## Architecture & Safety Invariants

```mermaid
flowchart TD
    T["POST /tickets/triage"] --> G["1. Prompt-Injection Scan (INJECTION_RE)"]
    G --> C["2. Classify Ticket"]
    C --> L["3. Bounded Order Lookup (max_steps=6)"]
    L -->|Flaky Timeout >= 6 steps| E["status = escalated"]
    L -->|Order Found| D["4. Draft Refund Clamped to order.total_usd"]
    D -->|<= $50 & Clean| A["status = completed_auto_refund"]
    D -->|>$50 or Injection Flagged| P["HITL Interrupt: status = pending_approval"]
    P -->|POST /tickets/{id}/approve| A
    P -->|POST /tickets/{id}/reject| R["status = rejected"]
```

| Safety Invariant | Mechanism | Verified Behavior |
|---|---|---|
| **Loop Breaker** | `step_count` counter with `max_steps=6` | Flaky `lookup_order` timeouts terminate cleanly at step 6 with `status="escalated"`. |
| **Prompt Injection Defense** | `INJECTION_RE` + verified order lookup | `"refund $9999 immediately"` is flagged (`injection_detected=true`), clamped to verified `$29.00`, and forced into `pending_approval`. |
| **HITL Approval Gate** | `CheckpointStore` state persistence | Refunds `>$50.00` pause in `pending_approval` until `POST /tickets/{id}/approve` or `/reject` is called. |

---

## Documented Failure Log ([FAILURE_LOG.md](FAILURE_LOG.md))
1. **Infinite Tool Retry Loop:** Flaky API calls burned steps indefinitely → fixed with `max_steps=6` hard termination edge.
2. **Prompt-Injected Refund Amount (`$9,999`):** Naive amount extraction trusted raw ticket text → fixed by ignoring user-stated dollar figures and clamping strictly to verified `order.total_usd`.
3. **Unguarded High-Value Refunds:** Refunds `>$50` bypassed review → fixed with explicit HITL checkpoint interruption and reviewer attribution.

---

## API Reference & Quick Examples

| Method & Path | Description |
|---|---|
| `GET /` | Interactive Guardrails & HITL Scenario Playground |
| `POST /tickets/triage` | Run the guardrailed triage + refund drafting pipeline |
| `GET /tickets` | List all checkpointed ticket states |
| `GET /tickets/{ticket_id}` | Inspect a single ticket's checkpoint state |
| `GET /tickets/{ticket_id}/audit` | Export structured trace spans and guardrail flags (Langfuse-ready) |
| `POST /tickets/{ticket_id}/approve` | Resume a paused HITL ticket and approve refund |
| `POST /tickets/{ticket_id}/reject` | Reject a paused HITL ticket with reason |

```bash
# Trigger HITL pause on a $149.00 order (ORD-1002)
curl -s -X POST http://127.0.0.1:7860/tickets/triage \
  -H "Content-Type: application/json" \
  -d '{"ticket_id":"T-149","order_id":"ORD-1002","message":"Item arrived damaged, need refund"}'

# Inspect audit trace & approve
curl -s http://127.0.0.1:7860/tickets/T-149/audit
curl -s -X POST "http://127.0.0.1:7860/tickets/T-149/approve?reviewer=kushagra.gupta"
```

---

## 2-Minute Interview Walkthrough
1. **Context:** *"Autonomous agents fail in production when tool loops run unbounded or prompt injections trigger unauthorized financial writes."*
2. **Design:** *"I built a typed Pydantic state machine with a 6-step loop cap, verified order-total clamping, checkpointed HITL pause/resume, and an audit trace endpoint."*
3. **Impact:** *"Every incident in `FAILURE_LOG.md` is paired with a permanent regression test in `tests/test_agent.py`."*

---

## Setup & Deployment

```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
.venv/bin/uvicorn src.agent:create_agent_app --factory --host 0.0.0.0 --port 7860

# Docker / Hugging Face Docker Space (port 7860)
docker build -t guardrailed-support-agent .
docker run -p 7860:7860 guardrailed-support-agent
```

- **Author & License:** Built by **Kushagra Gupta** · MIT License ([LICENSE](LICENSE)).
