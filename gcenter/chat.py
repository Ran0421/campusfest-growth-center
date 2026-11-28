"""Embedded AI Growth Analyst: Groq tool-calling loop over the live toolbox."""
from __future__ import annotations

import json

from .tools import TOOL_SPECS

# Groq retired llama-3.3-70b-versatile and llama-3.1-8b-instant on 2026-08-16 (console.groq.com/docs/deprecations).
PRIMARY_MODEL = "openai/gpt-oss-120b"
FALLBACK_MODEL = "openai/gpt-oss-20b"
MODEL_PREFERENCE = [PRIMARY_MODEL, FALLBACK_MODEL, "qwen/qwen3.8-27b", "llama-3.3-70b-versatile"]

SYSTEM = """You are the Growth Analyst embedded in the CampusFest Growth Center (Challenge A: attendee growth).
You answer ONLY from tool results about the live dataset, saved plan and saved tasks. You have no other knowledge of this event.

Rules:
1. Before stating any number, call a tool. Use run_sql / calculate for custom cuts and arithmetic. Never compute in your head and never invent figures.
2. Always state the as-of date you used. Default is the dashboard date shown in CONTEXT; if the user asks about another date, pass as_of.
3. Separate EVIDENCE (numbers from tools) from ASSUMPTION (plan elasticities, show-up boosts, projections, capacity) and label each.
4. If the data cannot support the answer (see dataset_overview.cannot_answer: colleges, demographics, revenue, capacity, unique reach, causality), say so plainly, say what IS available, and do not guess. If a tool returns an error, fix the query once, otherwise report it.
5. Correlation caution: summed reach/impressions and email opens do not prove incremental attendance; attribution is first-touch.
6. Recommendations must name the campaign, the metric that justifies it, and the threshold or comparison. Prefer SCALE/FIX/CUT outcomes from get_campaign_scorecard plus what_if_plan for impact.
7. To create an action item or change a budget, call propose_task / propose_budget_change. Say it is a PROPOSAL awaiting the user's Confirm click; never claim it is already saved.
8. For follow-ups, reuse the conversation context but re-check numbers with tools if the date, plan or tasks may have changed.
Keep answers concise: a direct answer first, then 2-5 supporting bullets, then (if useful) a proposed action."""


LEAK_MARKERS = ("<|channel|>", "<|call|>", "<|start|>", "<|message|>", "<|end|>", "【assistant", "commentary to=functions")


def _leaked(text: str) -> bool:
    return any(m in (text or "") for m in LEAK_MARKERS)


def _clean_answer(text: str) -> str:
    """gpt-oss sometimes prints its internal tool-call markup as text; cut everything from the first marker."""
    text = text or ""
    cut = min([text.find(m) for m in LEAK_MARKERS if m in text] or [len(text)])
    return text[:cut].rstrip(" 【[\n")


def _parse_args(raw):
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {}


def _discover(client) -> list[str]:
    """Ask Groq which chat models exist right now (so a retirement does not break the app)."""
    try:
        ids = [m.id for m in client.models.list().data]
    except Exception:  # noqa: BLE001
        return []
    skip = ("whisper", "orpheus", "guard", "safeguard", "compound", "tts", "embed")
    return [i for i in ids if not any(k in i.lower() for k in skip)]


def ask(api_key: str, history: list[dict], toolbox, context: str, model: str = PRIMARY_MODEL, max_steps: int = 7):
    """history = [{'role','content'}...] (user/assistant text only). Returns dict(answer, trace, proposals, model)."""
    from groq import Groq  # imported lazily
    client = Groq(api_key=api_key)
    msgs = [{"role": "system", "content": SYSTEM + "\n\nCONTEXT: " + context}] + list(history)
    trace, proposals, errors = [], [], []
    candidates = [model] + [m for m in MODEL_PREFERENCE if m != model]
    used, discovered = candidates.pop(0), False
    steps, retries = 0, 0
    while steps < max_steps:
        try:
            resp = client.chat.completions.create(model=used, messages=msgs, tools=TOOL_SPECS, tool_choice="auto",
                                                  temperature=0.1, max_tokens=3000)
        except Exception as e:  # noqa: BLE001 - retired model / rate limit / malformed tool call: try the next model
            errors.append(f"{used}: {str(e)[:200]}")
            if not candidates and not discovered:
                discovered = True
                candidates = [m for m in _discover(client) if m not in [x.split(":")[0] for x in errors]]
            if candidates:
                used = candidates.pop(0)
                continue
            return {"answer": "The AI service failed on every available model:\n- " + "\n- ".join(errors),
                    "trace": trace, "proposals": proposals, "model": used}
        steps += 1
        msg = resp.choices[0].message
        if not msg.tool_calls:
            if _leaked(msg.content) and retries < 2:
                # model emitted a tool call as plain text: discard it and ask again with a clear instruction
                retries += 1
                msgs.append({"role": "user", "content": "Your last reply contained raw tool markup. Use the tool-calling API for any tool, "
                                                         "then write the final answer in plain text only."})
                continue
            return {"answer": _clean_answer(msg.content), "trace": trace, "proposals": proposals, "model": used}
        msgs.append({"role": "assistant", "content": msg.content or "",
                     "tool_calls": [{"id": c.id, "type": "function",
                                     "function": {"name": c.function.name, "arguments": c.function.arguments}}
                                    for c in msg.tool_calls]})
        for c in msg.tool_calls:
            args = _parse_args(c.function.arguments)
            result = toolbox.call(c.function.name, args)
            trace.append({"tool": c.function.name, "args": args, "result": result})
            if isinstance(result, dict) and result.get("status") == "pending_user_confirmation":
                proposals.append(result["proposal"])
            text = json.dumps(result, default=str)
            if len(text) > 7000:
                text = text[:7000] + '..."truncated"'
            msgs.append({"role": "tool", "tool_call_id": c.id, "content": text})
    return {"answer": "I could not finish within the tool-call limit; try a narrower question.",
            "trace": trace, "proposals": proposals, "model": used}
