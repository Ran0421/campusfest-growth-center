"""Tools the embedded AI analyst can call. The LLM never sees raw data; it asks these functions, which compute
from the live dataset + live saved plan/tasks, so answers change when the data changes.

Write actions are NEVER executed by the model: propose_* tools return a pending proposal that the UI shows with a
Confirm button; only then does apply_proposal() write to the store.
"""
from __future__ import annotations

import ast
import datetime as dt
import json
import operator as op
import re
import sqlite3

import pandas as pd

from . import metrics as m
from . import planner
from .data import UNATTRIBUTED, date_bounds

DATA_GAPS = [
    "No venue capacity in the dataset (capacity is a planning assumption in settings).",
    "No college / city / demographic fields, so questions about specific colleges, cities, age or course cannot be answered.",
    "No revenue, ticket price or sponsorship data in this track.",
    "Daily marketing counts are anonymous events (impressions, clicks, sessions) - NOT unique people; summed reach does not prove incremental attendance.",
    "Spend exists only per campaign per day; walk-ins and unattributed people have no spend.",
    "Attribution = recorded first-touch campaign (people), registration campaign (registrations), check-in campaign (attendance). Other attribution models are not in the data.",
    "No post-event survey or satisfaction data.",
    "2026-plan elasticities, show-up boosts, walk-in counts and capacity are assumptions, not measured facts.",
]

TOOL_SPECS = [
    {"type": "function", "function": {
        "name": "dataset_overview",
        "description": "Describe tables, columns, date range, metric definitions and what the data CANNOT answer. Call when unsure whether a question is answerable.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "get_funnel",
        "description": "Overall funnel (anonymous reach -> identified -> registered -> confirmed -> attended), spend and targets vs actuals as of a date (YYYY-MM-DD, end of day IST). Default = dashboard date.",
        "parameters": {"type": "object", "properties": {"as_of": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "get_campaign_scorecard",
        "description": "Per-campaign funnel, conversion rates, cost per registration/attendee, bottleneck diagnosis and SCALE/HOLD/FIX/CUT recommendation with reason, as of a date.",
        "parameters": {"type": "object", "properties": {"as_of": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "run_sql",
        "description": "Read-only SQLite SELECT over cleaned, de-duplicated tables: people, campaigns, daily, interactions, registrations, history, checkins, targets, person_stage (one row per external person at the dashboard date with flags registered/confirmed/attended and campaign ids). Use for any custom cut or arithmetic. Dates are ISO strings.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "calculate",
        "description": "Evaluate a plain arithmetic expression (+ - * / ** parentheses) exactly. Use instead of mental math.",
        "parameters": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]}}},
    {"type": "function", "function": {
        "name": "get_plan",
        "description": "Next-edition plan as saved: budget per campaign, elasticity, show-up boost, projected attendees vs base/stretch targets and capacity.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "what_if_plan",
        "description": "Project next-edition attendees for a hypothetical budget allocation WITHOUT saving. budgets is a map campaign_id -> INR; unspecified campaigns keep their saved budget.",
        "parameters": {"type": "object", "properties": {"budgets": {"type": "object", "additionalProperties": {"type": "number"}}}, "required": ["budgets"]}}},
    {"type": "function", "function": {
        "name": "list_tasks",
        "description": "List execution tasks with owner, due date, status, priority; flags overdue vs today. Optional filters.",
        "parameters": {"type": "object", "properties": {"status": {"type": "string"}, "owner": {"type": "string"}, "campaign_id": {"type": "string"}}}}},
    {"type": "function", "function": {
        "name": "propose_task",
        "description": "Propose a new action item. NOT saved until the user clicks Confirm in the UI. Always include a clear title, owner, due_date (YYYY-MM-DD), campaign_id if relevant and a one-line rationale grounded in data.",
        "parameters": {"type": "object", "properties": {
            "title": {"type": "string"}, "owner": {"type": "string"}, "due_date": {"type": "string"},
            "campaign_id": {"type": "string"}, "priority": {"type": "string", "enum": ["P1", "P2", "P3"]},
            "rationale": {"type": "string"}}, "required": ["title", "owner", "due_date", "rationale"]}}},
    {"type": "function", "function": {
        "name": "propose_budget_change",
        "description": "Propose changing a campaign's next-edition budget in the saved plan. NOT saved until the user confirms.",
        "parameters": {"type": "object", "properties": {
            "campaign_id": {"type": "string"}, "new_budget": {"type": "number"}, "rationale": {"type": "string"}},
            "required": ["campaign_id", "new_budget", "rationale"]}}},
]


# ---------- safe arithmetic ------------------------------------------------
_OPS = {ast.Add: op.add, ast.Sub: op.sub, ast.Mult: op.mul, ast.Div: op.truediv, ast.Pow: op.pow,
        ast.USub: op.neg, ast.UAdd: op.pos, ast.Mod: op.mod}


def _eval(n):
    if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
        return n.value
    if isinstance(n, ast.BinOp) and type(n.op) in _OPS:
        a, b = _eval(n.left), _eval(n.right)
        if isinstance(n.op, ast.Pow) and abs(b) > 10:
            raise ValueError("exponent too large")
        return _OPS[type(n.op)](a, b)
    if isinstance(n, ast.UnaryOp) and type(n.op) in _OPS:
        return _OPS[type(n.op)](_eval(n.operand))
    raise ValueError("unsupported expression")


def _clean(o):
    """Make pandas/numpy objects JSON-safe and round floats."""
    if isinstance(o, pd.DataFrame):
        return [_clean(r) for r in o.to_dict("records")]
    if isinstance(o, dict):
        return {str(k): _clean(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_clean(v) for v in o]
    if isinstance(o, (pd.Timestamp, dt.date, dt.datetime)):
        return str(o)[:19]
    try:
        if pd.isna(o):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(o, "item"):
        o = o.item()
    if isinstance(o, float):
        return round(o, 4)
    return o


class Toolbox:
    def __init__(self, t, store, as_of=None):
        self.t, self.store = t, store
        _, end, *_ = date_bounds(t)
        self.as_of = pd.Timestamp(as_of or end).normalize()
        self._sql = None

    # ---- helpers ---------------------------------------------------------
    def _date(self, s):
        if not s:
            return self.as_of
        try:
            d = pd.Timestamp(s).normalize()
        except Exception as e:  # noqa: BLE001
            raise ValueError(f"Bad date '{s}', use YYYY-MM-DD") from e
        start, end, *_ = date_bounds(self.t)
        if d < start.normalize() or d > end.normalize():
            raise ValueError(f"Date {d.date()} is outside data coverage {start.date()}..{end.date()}")
        return d

    def _plan_rows(self):
        return [{"campaign_id": r["campaign_id"], "budget": r["budget"], "elasticity": r["elasticity"],
                 "show_boost": r["show_boost"]} for r in self.store.plan()]

    def _project(self, rows):
        s = self.store
        return planner.project(self.t, rows, s.get_setting("walkins", 150, float), s.get_setting("addon", 0, float),
                               s.get_setting("capacity", 5000, float),
                               s.get_setting("tooling_cost", 0, float))

    def _sql_conn(self):
        if self._sql is None:
            c = sqlite3.connect(":memory:", check_same_thread=False)
            for name in ["people", "campaigns", "daily", "interactions", "registrations", "history", "checkins", "targets"]:
                df = self.t[name].copy()
                for col in df.columns:
                    if pd.api.types.is_datetime64_any_dtype(df[col]):
                        df[col] = df[col].dt.strftime("%Y-%m-%d %H:%M:%S")
                df.to_sql(name, c, index=False)
            ps = m.person_table(self.t, self.as_of)
            ps.to_sql("person_stage", c, index=False)
            self._sql = c
        return self._sql

    # ---- read tools ------------------------------------------------------
    def dataset_overview(self):
        start, end, ev0, ev1 = date_bounds(self.t)
        return {"coverage": f"{start.date()} to {end.date()}", "event": f"{ev0} to {ev1}",
                "dashboard_as_of": str(self.as_of.date()),
                "tables": {k: {"rows": int(len(v)), "columns": list(v.columns)} for k, v in self.t.items()},
                "plus_table": "person_stage(person_id, first_campaign_id, campaign_id, reg_campaign_id, att_campaign_id, registered, confirmed, attended) at dashboard date",
                "definitions": {
                    "identified": "distinct external people first seen <= date (campaign = first-touch campaign)",
                    "registered": "distinct external people with a registration <= date",
                    "confirmed": "registered people whose latest status version <= date is 'confirmed'",
                    "attended": "distinct external people with result=admitted AND verification=verified check-in <= date",
                    "show_up_rate": "attended / registered", "spend": "net posted daily marketing spend in whole INR"},
                "cannot_answer": DATA_GAPS}

    def get_funnel(self, as_of=None):
        d = self._date(as_of)
        return {"funnel": m.funnel_totals(self.t, d), "targets": m.active_targets(self.t, d),
                "targets_vs_actuals": m.targets_vs_actuals(self.t, d), "projection": m.projection(
                    self.t, d, self.store.get_setting("assumed_show_up", 0.69, float))}

    def get_campaign_scorecard(self, as_of=None):
        d = self._date(as_of)
        sc = m.scorecard(self.t, d)
        cols = ["campaign_id", "campaign_name", "owner_name", "identified", "registered", "confirmed", "attended", "spend",
                "reg_rate", "confirm_rate", "show_up_rate", "cost_per_registration", "cost_per_attendee", "optout_rate",
                "action", "action_reason", "bottleneck"]
        return {"as_of": str(d.date()), "basis": sc.attrs.get("basis"), "campaigns": sc[cols]}

    def run_sql(self, query):
        q = (query or "").strip().rstrip(";")
        if not re.match(r"^(select|with)\b", q, re.I) or ";" in q:
            return {"error": "Only a single read-only SELECT/WITH statement is allowed."}
        if re.search(r"\b(insert|update|delete|drop|alter|create|attach|pragma|replace)\b", q, re.I):
            return {"error": "Write/DDL keywords are not allowed."}
        try:
            c = self._sql_conn()
            c.execute("PRAGMA query_only=ON")
            df = pd.read_sql_query(q, c)
        except Exception as e:  # noqa: BLE001
            return {"error": f"SQL error: {e}"}
        out = {"row_count": int(len(df)), "rows": df.head(100)}
        if len(df) > 100:
            out["note"] = "truncated to first 100 rows"
        return out

    def calculate(self, expression):
        try:
            return {"expression": expression, "result": _eval(ast.parse(expression.strip(), mode="eval").body)}
        except Exception as e:  # noqa: BLE001
            return {"error": f"Cannot evaluate: {e}"}

    def get_plan(self):
        rows = self._plan_rows()
        res = self._project(rows)
        s = self.store
        return {"targets": {"base": s.get_setting("target_base", 3100, float), "stretch": s.get_setting("target_stretch", 4000, float)},
                "baseline_attendees_last_edition": res["baseline_attendees"],
                "projection": {k: v for k, v in res.items() if k != "table"}, "by_campaign": res["table"],
                "assumptions": "elasticity, show_boost, walkins, addon, capacity are editable assumptions"}

    def what_if_plan(self, budgets):
        rows = self._plan_rows()
        known = {r["campaign_id"] for r in rows}
        bad = [k for k in (budgets or {}) if k not in known]
        if bad:
            return {"error": f"Unknown campaign ids {bad}. Valid: {sorted(known)}"}
        for r in rows:
            if r["campaign_id"] in budgets:
                r["budget"] = float(budgets[r["campaign_id"]])
        res = self._project(rows)
        saved = self._project(self._plan_rows())
        return {"scenario": {k: v for k, v in res.items() if k != "table"}, "by_campaign": res["table"],
                "vs_saved_plan": {"saved_total_attendees": saved["total_attendees"],
                                  "delta_attendees": res["total_attendees"] - saved["total_attendees"],
                                  "delta_budget": res["total_budget"] - saved["total_budget"]},
                "saved": False}

    def list_tasks(self, status=None, owner=None, campaign_id=None):
        today = dt.date.today().isoformat()
        rows = []
        for r in self.store.tasks():
            if status and r["status"] != status or owner and owner.lower() not in (r["owner"] or "").lower() \
                    or campaign_id and r["campaign_id"] != campaign_id:
                continue
            r = dict(r)
            r["overdue"] = bool(r["due_date"] and r["due_date"] < today and r["status"] != "done")
            rows.append(r)
        return {"today": today, "count": len(rows), "tasks": rows}

    # ---- proposals (write actions need user confirmation) -----------------
    def propose_task(self, title, owner, due_date, rationale, campaign_id="", priority="P2"):
        if campaign_id and campaign_id not in set(self.t["campaigns"].campaign_id):
            return {"error": f"Unknown campaign_id {campaign_id}"}
        try:
            dt.date.fromisoformat(due_date)
        except ValueError:
            return {"error": "due_date must be YYYY-MM-DD"}
        return {"status": "pending_user_confirmation", "proposal": {
            "kind": "task", "title": title, "owner": owner, "due_date": due_date, "campaign_id": campaign_id,
            "priority": priority, "rationale": rationale}}

    def propose_budget_change(self, campaign_id, new_budget, rationale):
        plan = {r["campaign_id"]: r for r in self.store.plan()}
        if campaign_id not in plan:
            return {"error": f"Unknown campaign_id {campaign_id}. Valid: {sorted(plan)}"}
        rows = self._plan_rows()
        before = self._project(rows)["total_attendees"]
        for r in rows:
            if r["campaign_id"] == campaign_id:
                r["budget"] = float(new_budget)
        after = self._project(rows)["total_attendees"]
        return {"status": "pending_user_confirmation", "proposal": {
            "kind": "plan_budget", "campaign_id": campaign_id, "old_budget": plan[campaign_id]["budget"],
            "new_budget": float(new_budget), "projected_attendee_change": round(after - before, 1), "rationale": rationale}}

    # ---- dispatcher ------------------------------------------------------
    def call(self, name, args):
        fn = {"dataset_overview": self.dataset_overview, "get_funnel": self.get_funnel,
              "get_campaign_scorecard": self.get_campaign_scorecard, "run_sql": self.run_sql, "calculate": self.calculate,
              "get_plan": self.get_plan, "what_if_plan": self.what_if_plan, "list_tasks": self.list_tasks,
              "propose_task": self.propose_task, "propose_budget_change": self.propose_budget_change}.get(name)
        if fn is None:
            return {"error": f"Unknown tool {name}"}
        try:
            return _clean(fn(**(args or {})))
        except TypeError as e:
            return {"error": f"Bad arguments for {name}: {e}"}
        except ValueError as e:
            return {"error": str(e)}


def apply_proposal(store, proposal: dict, actor="ai-confirmed") -> str:
    """Executed ONLY after the user clicks Confirm."""
    if proposal["kind"] == "task":
        tid = store.add_task(proposal["title"], campaign_id=proposal.get("campaign_id", ""), owner=proposal["owner"],
                             due_date=proposal["due_date"], priority=proposal.get("priority", "P2"),
                             description=proposal.get("rationale", ""), source="ai", idea="", actor=actor)
        return f"Task #{tid} created."
    if proposal["kind"] == "plan_budget":
        rows = store.plan()
        for r in rows:
            if r["campaign_id"] == proposal["campaign_id"]:
                r["budget"] = proposal["new_budget"]
        store.save_plan(rows, actor=actor)
        return f"Budget for {proposal['campaign_id']} set to {proposal['new_budget']:,.0f}."
    return "Unknown proposal."
