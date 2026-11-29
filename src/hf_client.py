"""Hugging Face Inference API helpers for Guardrailed Support Agent.

Uses facebook/bart-large-mnli for zero-shot intent classification.
HF_TOKEN loaded from .env or environment.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from pathlib import Path


def _load_token() -> str | None:
    token = os.getenv("HF_TOKEN")
    if token:
        return token
    env_file = Path(__file__).resolve().parents[1] / ".env"
    if env_file.exists():
        for line in env_file.read_text().splitlines():
            if line.startswith("HF_TOKEN="):
                return line.split("=", 1)[1].strip()
    return None


HF_TOKEN = _load_token()
_ZSC_URL = "https://api-inference.huggingface.co/models/facebook/bart-large-mnli"
_GEN_URL = "https://api-inference.huggingface.co/models/mistralai/Mistral-7B-Instruct-v0.3"

INTENT_LABELS = ["refund request", "technical support", "billing inquiry",
                 "account issue", "general question", "escalation"]


def _hf_post(url: str, payload: dict) -> dict | list:
    if not HF_TOKEN:
        return {"error": "HF_TOKEN not set"}
    data = json.dumps(payload).encode()
    req = urllib.request.Request(
        url, data=data,
        headers={"Authorization": f"Bearer {HF_TOKEN}", "Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read())
    except urllib.error.HTTPError as e:
        return {"error": f"HTTP {e.code}: {e.read().decode(errors='replace')[:200]}"}
    except Exception as exc:  # noqa: BLE001
        return {"error": str(exc)}


def classify_intent(text: str) -> dict[str, float]:
    """Zero-shot intent classification using BART-MNLI."""
    result = _hf_post(_ZSC_URL, {
        "inputs": text,
        "parameters": {"candidate_labels": INTENT_LABELS},
    })
    if "error" in result:
        return {"unknown": 1.0}
    labels = result.get("labels", [])
    scores = result.get("scores", [])
    return dict(zip(labels, scores))


def generate_response(system: str, user_message: str) -> str:
    """Generate a guardrailed response using Mistral via HF Inference API."""
    prompt = f"[INST] {system}\n\nCustomer: {user_message}\n\nAgent: [/INST]"
    result = _hf_post(_GEN_URL, {
        "inputs": prompt,
        "parameters": {"max_new_tokens": 200, "return_full_text": False},
    })
    if isinstance(result, list) and result:
        return result[0].get("generated_text", "").strip()
    return str(result)
