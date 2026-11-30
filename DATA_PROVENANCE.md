# Data Provenance

- Order fixtures: `SAMPLE_ORDERS` in `src/agent.py` — synthetic orders used to exercise refund limits and HITL approval.
- Prompt-injection cases: deterministic test strings in `tests/` and UI presets.
- Open-source reference data: [`kushagragupta1998/ai-portfolio-open-data`](https://huggingface.co/datasets/kushagragupta1998/ai-portfolio-open-data) includes an MIT-licensed customer-support ticket sample for routing/classification experiments.
- No external dataset is required at runtime.
