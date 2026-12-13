"""Deterministic offline stand-in for the model (QA_ATLAS_AI_PROVIDER=mock).

It reads the same sanitized payload a real model would receive and produces schema-valid output
derived from that payload by simple rules. It is NOT an LLM and every stored result is labelled
with provider 'mock' so the UI can say so.
"""

from __future__ import annotations

import json
import re
from typing import Any


def _payload(user: str) -> dict[str, Any]:
    m = re.search(r"<untrusted_data>\n(.*)\n</untrusted_data>", user, re.S)
    return json.loads(m.group(1)) if m else {}


def demo_handler(system: str, user: str) -> dict[str, Any]:
    purpose = (re.match(r"PURPOSE: (\w+)", user) or [None, ""])[1]
    data = _payload(user)
    if purpose == "investigation":
        hyps: list[dict[str, Any]] = []
        for ev in data.get("evidence", []):
            d = ev.get("data", {})
            bad = [e for e in d.get("events", []) if e.get("status", 0) >= 500]
            if bad:
                hyps.append(
                    {
                        "statement": f"Backend fault behind {bad[0]['url']} (HTTP {bad[0]['status']}) may have prevented the UI state the test waits for.",
                        "confidence": 0.55,
                        "evidence_ids": [ev["id"]],
                        "next_step": "Inspect server logs for this request.",
                    }
                )
            if ev["kind"] == "log" and d.get("entries"):
                hyps.append(
                    {
                        "statement": f"Application log reports: {d['entries'][0].get('msg', '')[:120]}",
                        "confidence": 0.5,
                        "evidence_ids": [ev["id"]],
                        "next_step": "Locate the code path named in the log entry.",
                    }
                )
            if ev["kind"] == "http" and d.get("ms", 0) > 1000:
                hyps.append(
                    {
                        "statement": f"{d['path']} is slow ({d['ms']} ms); a performance regression is plausible.",
                        "confidence": 0.45,
                        "evidence_ids": [ev["id"]],
                        "next_step": "Profile the endpoint.",
                    }
                )
        return {
            "summary": f"Mock analysis of '{data.get('test')}': {len(hyps)} evidence-linked hypotheses produced by rules, not by a language model.",
            "hypotheses": hyps[:3],
        }
    if purpose == "change_interpretation":
        concerns = [
            {"file": f["path"], "concern": f"Touches {', '.join(f['sensitive'])} logic; verify related behaviour."}
            for f in data.get("files", [])
            if f.get("sensitive")
        ]
        return {
            "summary": f"{len(data.get('files', []))} files changed; {len(concerns)} touch sensitive logic (mock rules).",
            "behavioural_concerns": concerns[:8],
        }
    if purpose == "test_generation":
        from app.generation.generator import deterministic_proposals

        props = deterministic_proposals(data.get("requirement", ""), data.get("known_api_routes", []))
        out = []
        for p in props[:3]:
            steps = p["steps"] if p["type"] == "browser" else [{k: v for k, v in s.items() if k != "action"} for s in p["steps"]]
            out.append(
                {
                    "title": p["title"],
                    "type": p["type"],
                    "preconditions": p["preconditions"],
                    "expected": p["expected"],
                    "test_data": p["test_data"],
                    "steps": steps,
                    "code_draft": "",
                }
            )
        return {
            "proposals": out
            or [
                {
                    "title": "Home page loads",
                    "type": "browser",
                    "preconditions": [],
                    "expected": ["Heading visible"],
                    "test_data": {},
                    "steps": [{"action": "goto", "path": "/"}, {"action": "expect_visible", "selector": "h1"}],
                }
            ]
        }
    if purpose == "run_summary":
        return {"summary": "Mock summary of the execution.", "recommendations": ["Review failed tests first."]}
    return {}
