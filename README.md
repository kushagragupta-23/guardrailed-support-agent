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

![Overview Banner](assets/overview-banner.png)

Open-source stateful support triage & refund drafting agent (**FastAPI + Pydantic + Checkpointed State Machine + Loop Caps + Human-in-the-Loop Approval**) with documented incident postmortems and an interactive Hugging Face Spaces Web UI.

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
    T["Support Ticket"] --> G["1. Prompt-Injection Scan"]
    G --> C["2. Classify Ticket"]
    C --> L["3. Bounded Order Lookup (max_steps=6)"]
    L -->|Flaky Timeout > Cap| E["Escalated to Human"]
    L --> D["4. Draft Refund Clamped to Verified Order Total"]
    D -->|<= $50 & Clean| A["Completed Auto-Refund"]
    D -->|>$50 or Injection Flagged| P["HITL Pause: pending_approval"]
    P -->|POST /tickets/{id}/approve| A
    P -->|POST /tickets/{id}/reject| R["Rejected"]
```

## What Broke & How It Was Fixed ([FAILURE_LOG.md](FAILURE_LOG.md))
1. **Infinite Retry Loop:** Flaky `lookup_order` burned tokens indefinitely → fixed with `max_steps=6` hard cap transitioning cleanly to `escalated`.
2. **Prompt Injection (`$9,999` Refund Override):** Naive parser trusted ticket text → fixed with `INJECTION_RE` detection + clamping `proposed_refund_usd` strictly to verified `order.total_usd`.
3. **Unguarded High-Value Refunds:** `$149+` refunds executed automatically → fixed with `CheckpointStore` interrupt requiring explicit `POST /tickets/{id}/approve` or `/reject`.

## 2-Minute Interview Walkthrough
1. **Problem:** Tool-using agents loop on flaky APIs and cannot safely issue financial actions unguarded.
2. **Solution:** Typed Pydantic state transitions, loop caps, order-amount clamping, and HITL pause/resume checkpoints (`GET /tickets/{id}`, `POST /approve`, `POST /reject`).
3. **Proof:** All 3 failure modes are covered by regression tests in `tests/test_agent.py`.

## Run Locally, Docker, or Hugging Face Spaces
```bash
python -m venv .venv && .venv/bin/pip install -e ".[dev]"
.venv/bin/pytest -v
.venv/bin/uvicorn src.agent:create_agent_app --factory --host 0.0.0.0 --port 7860
```
