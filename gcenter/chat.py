"""Embedded AI Growth Analyst: Groq tool-calling loop over the live toolbox."""
from __future__ import annotations

import json

from .tools import TOOL_SPECS

PRIMARY_MODEL = "llama-3.3-70b-versatile"
FALLBACK_MODEL = "llama-3.1-8b-instant"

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


def _parse_args(raw):
    try:
        return json.loads(raw) if raw else {}
    except json.JSONDecodeError:
        return {}


def ask(api_key: str, history: list[dict], toolbox, context: str, model: str = PRIMARY_MODEL, max_steps: int = 7):
    """history = [{'role','content'}...] (user/assistant text only). Returns dict(answer, trace, proposals, model)."""
    from groq import Groq  # imported lazily
    client = Groq(api_key=api_key)
    msgs = [{"role": "system", "content": SYSTEM + "\n\nCONTEXT: " + context}] + list(history)
    trace, proposals, used = [], [], model
    for _ in range(max_steps):
        try:
            resp = client.chat.completions.create(model=used, messages=msgs, tools=TOOL_SPECS, tool_choice="auto",
                                                  temperature=0.1, max_tokens=1500)
        except Exception as e:  # noqa: BLE001 - malformed tool call / rate limit: retry once on fallback model
            if used != FALLBACK_MODEL:
                used = FALLBACK_MODEL
                continue
            return {"answer": f"The AI service failed: {e}", "trace": trace, "proposals": proposals, "model": used}
        msg = resp.choices[0].message
        if not msg.tool_calls:
            return {"answer": msg.content or "", "trace": trace, "proposals": proposals, "model": used}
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
