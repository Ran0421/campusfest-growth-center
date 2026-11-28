"""CampusFest Growth Center - dashboard + campaign/task manager + embedded AI analyst (Streamlit)."""
from __future__ import annotations

import datetime as dt
import os
import shutil

import altair as alt
import pandas as pd
import streamlit as st

from gcenter import chat, data, metrics as m, planner, seed, store as store_mod, tools

st.set_page_config(page_title="CampusFest Growth Center", page_icon="🎪", layout="wide")

ORIGINAL = "data/Attendee_Dataset.xlsx"
ACTIVE = "data/active_dataset.xlsx"
ACTION_COLOR = {"SCALE": "🟢", "HOLD": "🔵", "FIX": "🟠", "CUT": "🔴", "WATCH": "⚪"}


def secret(name, default=""):
    try:
        return st.secrets.get(name, os.getenv(name, default))
    except Exception:  # noqa: BLE001
        return os.getenv(name, default)


# ---------------------------------------------------------------- resources
@st.cache_resource
def get_tables(path: str, mtime: float):
    return data.load(path)


@st.cache_resource
def get_store():
    s = store_mod.Store(store_mod.make_backend(secret("SUPABASE_URL") or None, secret("SUPABASE_KEY") or None))
    return s


def active_path():
    return ACTIVE if os.path.exists(ACTIVE) else ORIGINAL


path = active_path()
try:
    T = get_tables(path, os.path.getmtime(path))
except data.DatasetError as e:
    st.error(f"Dataset problem: {e}")
    if os.path.exists(ACTIVE):
        os.remove(ACTIVE)
        st.cache_resource.clear()
        st.rerun()
    st.stop()
S = get_store()
seed.ensure_seed(S, T)
start, end, ev_start, ev_end = data.date_bounds(T)
camp_names = dict(zip(T["campaigns"].campaign_id, T["campaigns"].campaign_name))
owners = sorted(set(T["campaigns"].owner_name))

# ---------------------------------------------------------------- sidebar
with st.sidebar:
    st.title("🎪 Growth Center")
    st.caption(f"{T['event'].iloc[0].event_name} · baseline data {start.date()} → {end.date()}")
    as_of = st.date_input("Dashboard as-of date (end of day IST)", value=end.date(),
                          min_value=start.date(), max_value=end.date(),
                          help="Time-travel: nothing after this date leaks into the numbers.")
    st.divider()
    key = secret("GROQ_API_KEY") or st.text_input("Groq API key (for AI Analyst)", type="password")
    model = st.selectbox("LLM", [chat.PRIMARY_MODEL, chat.FALLBACK_MODEL], index=0)
    st.divider()
    st.markdown("**Storage**")
    st.caption(("✅ " if S.b.kind.startswith("Supabase") else "⚠️ ") + S.b.kind)
    if S.b.error:
        st.error(S.b.error)
    st.divider()
    st.markdown("**Dataset**")
    st.caption("Active: " + ("uploaded dataset" if path == ACTIVE else "original Attendee_Dataset.xlsx"))
    up = st.file_uploader("Load a changed dataset (same sheet format)", type=["xlsx"])
    if up is not None and st.button("Use uploaded dataset"):
        try:
            data.load(up)  # validate first
            with open(ACTIVE, "wb") as f:
                f.write(up.getvalue())
            st.cache_resource.clear()
            S.log("user", "dataset_replaced", up.name)
            st.rerun()
        except data.DatasetError as e:
            st.error(str(e))
    if path == ACTIVE and st.button("Restore original dataset"):
        os.remove(ACTIVE)
        st.cache_resource.clear()
        S.log("user", "dataset_restored", "")
        st.rerun()

as_of_ts = pd.Timestamp(as_of)
tb = tools.Toolbox(T, S, as_of_ts)
tabs = st.tabs(["📊 Command Center", "🎯 Campaigns & Diagnosis", "🧮 Next-Edition Planner", "✅ Execution", "🤖 AI Analyst"])

# ================================================================ 1. COMMAND CENTER
with tabs[0]:
    f = m.funnel_totals(T, as_of_ts)
    tg = m.active_targets(T, as_of_ts)
    st.subheader(f"Where are we on {as_of_ts.date()}?")
    st.caption(f"Targets in force: **{tg.get('target_version', 'n/a')}** (effective {tg.get('effective_at', '')[:10]})")
    c = st.columns(5)
    c[0].metric("Identified people", f"{f['identified']:,}", f"{f['identified'] - tg.get('identified_goal', 0):+,.0f} vs goal")
    c[1].metric("Registered", f"{f['registered']:,}", f"{f['registered'] - tg.get('registration_goal', 0):+,.0f} vs goal")
    c[2].metric("Confirmed", f"{f['confirmed']:,}")
    c[3].metric("Verified attendees", f"{f['attended']:,}", f"{f['attended'] - tg.get('attendee_goal', 0):+,.0f} vs goal")
    cpa = f["spend_inr"] / f["attended"] if f["attended"] else None
    c[4].metric("Spend (INR)", f"{f['spend_inr']:,}", f"{f['spend_inr'] - tg.get('budget_inr', 0):+,.0f} vs cap", delta_color="inverse")
    if cpa:
        st.caption(f"Cost per verified attendee: **₹{cpa:,.0f}**")

    left, right = st.columns([1, 1])
    with left:
        st.markdown("**Funnel (distinct external people)**")
        stages = ["identified", "registered", "confirmed", "attended"]
        fd = pd.DataFrame({"stage": stages, "people": [f[s] for s in stages]})
        fd["conv"] = [""] + [f"{fd.people[i] / fd.people[i - 1]:.0%} of prev" if fd.people[i - 1] else "" for i in range(1, 4)]
        base = alt.Chart(fd).encode(y=alt.Y("stage:N", sort=stages, title=None), x=alt.X("people:Q", title=None))
        st.altair_chart(base.mark_bar() + base.mark_text(align="left", dx=4).encode(text=alt.Text("people:Q")), use_container_width=True)
        st.dataframe(fd, hide_index=True, use_container_width=True)
        st.caption(f"Anonymous activity (not unique people): {f['anon_impressions']:,} impressions · {f['anon_clicks']:,} clicks · "
                   f"{f['anon_landing_sessions']:,} landing sessions · {f['anon_registration_starts']:,} form starts")
    with right:
        st.markdown("**Targets vs actuals**")
        tva = m.targets_vs_actuals(T, as_of_ts)
        if len(tva):
            show = tva.copy()
            show["pct_of_target"] = (show.pct_of_target * 100).round(1).astype(str) + "%"
            st.dataframe(show, hide_index=True, use_container_width=True)
        pr = m.projection(T, as_of_ts, S.get_setting("assumed_show_up", 0.69, float))
        if pr["mode"] == "projection":
            st.info(f"**Projection (estimate):** {pr['projected_registered']:,} registrations → ~{pr['projected_attended']:,} attendees. "
                    f"{pr['basis']}. Days to event: {pr['days_to_event']}.")
        else:
            st.success(f"Event complete. Actual verified attendees: **{pr['projected_attended']:,}**.")

    st.markdown("**Cumulative growth**")
    tr = m.daily_trend(T, as_of_ts)
    long = tr.melt("date", ["identified", "registered", "attended"], var_name="stage", value_name="people")
    st.altair_chart(alt.Chart(long).mark_line().encode(x="date:T", y="people:Q", color="stage:N"), use_container_width=True)

    st.markdown("**Next-edition plan vs ambition** (from the Planner tab, saved plan)")
    rows = [{"campaign_id": r["campaign_id"], "budget": r["budget"], "elasticity": r["elasticity"], "show_boost": r["show_boost"]} for r in S.plan()]
    pj = planner.project(T, rows, S.get_setting("walkins", 150, float), S.get_setting("addon", 0, float), S.get_setting("capacity", 5000, float),
                         S.get_setting("tooling_cost", 0, float))
    tb_, ts_ = S.get_setting("target_base", 3100, float), S.get_setting("target_stretch", 4000, float)
    pc = st.columns(4)
    pc[0].metric("Last edition attendees", f"{pj['baseline_attendees']:,}")
    pc[1].metric("Plan projection", f"{pj['total_attendees']:,.0f}", f"{pj['total_attendees'] - tb_:+,.0f} vs base {tb_:,.0f}")
    pc[2].metric("Stretch target", f"{ts_:,.0f}", f"{pj['total_attendees'] - ts_:+,.0f} gap", delta_color="off")
    pc[3].metric("Plan budget", f"₹{pj['total_budget']:,.0f}", f"₹{pj['cost_per_attendee']:,.0f}/attendee", delta_color="off")

# ================================================================ 2. CAMPAIGNS
with tabs[1]:
    sc = m.scorecard(T, as_of_ts)
    basis = sc.attrs["basis"]
    st.subheader("Which campaigns work, which don't, and why")
    st.caption(f"Decision basis at this date: efficiency = **{basis['efficiency_metric']}**, quality = **{basis['quality_metric']}** "
               f"(median efficiency ₹{basis['median_efficiency']:,.0f}, portfolio quality {basis['portfolio_quality']:.0%}). "
               "SCALE: ≤0.9× median cost and quality ≥ portfolio · CUT: ≥1.5× median cost and quality < portfolio · FIX: quality <90% of portfolio or cost ≥1.25× median · else HOLD.")
    show = sc.copy()
    show.insert(0, "call", show.action.map(lambda a: f"{ACTION_COLOR.get(a, '')} {a}"))
    for col in ["reg_rate", "confirm_rate", "show_up_rate", "optout_rate"]:
        show[col] = (show[col] * 100).round(1)
    cols = ["call", "campaign_id", "campaign_name", "owner_name", "identified", "registered", "confirmed", "attended", "spend",
            "reg_rate", "confirm_rate", "show_up_rate", "cost_per_registration", "cost_per_attendee", "optout_rate", "bottleneck"]
    st.dataframe(show[cols].round(0), hide_index=True, use_container_width=True,
                 column_config={"reg_rate": "reg %", "confirm_rate": "confirm %", "show_up_rate": "show-up %", "optout_rate": "opt-out %"})
    g1, g2 = st.columns(2)
    with g1:
        eff_col = "cost_per_attendee" if basis["efficiency_metric"] == "cost/attendee" else "cost_per_registration"
        st.markdown(f"**{basis['efficiency_metric'].title()} (₹, lower is better)**")
        st.altair_chart(alt.Chart(sc).mark_bar().encode(x=alt.X("campaign_name:N", sort="-y", title=None), y=f"{eff_col}:Q",
                        color=alt.Color("action:N", legend=alt.Legend(title="call"))), use_container_width=True)
    with g2:
        q_col = "show_up_rate" if basis["quality_metric"] == "show-up rate" else "confirm_rate"
        st.markdown(f"**{basis['quality_metric'].title()}**")
        st.altair_chart(alt.Chart(sc).mark_bar().encode(x=alt.X("campaign_name:N", sort="-y", title=None),
                        y=alt.Y(f"{q_col}:Q", axis=alt.Axis(format="%")), color=alt.Color("action:N", legend=None)), use_container_width=True)
    st.markdown("**Why each call was made**")
    for _, r in sc.iterrows():
        st.markdown(f"- {ACTION_COLOR.get(r.action, '')} **{r.campaign_name}** → **{r.action}**: {r.action_reason}. Bottleneck: {r.bottleneck}.")
    st.divider()
    st.markdown("**Turn a recommendation into an action**")
    ca, cb, cc = st.columns([2, 2, 1])
    pick = ca.selectbox("Campaign", sc.campaign_id.tolist(), format_func=lambda x: f"{x} · {camp_names[x]}")
    row = sc[sc.campaign_id == pick].iloc[0]
    due = cb.date_input("Due", value=dt.date.today() + dt.timedelta(days=7), key="camp_due")
    if cc.button("Create task", use_container_width=True):
        tid = S.add_task(f"{row.action}: {row.campaign_name}", campaign_id=pick, owner=row.owner_name, due_date=due.isoformat(),
                         priority="P1" if row.action in ("CUT", "FIX") else "P2", description=row.action_reason, source="dashboard")
        st.success(f"Task #{tid} created for {row.owner_name}. See Execution tab.")

# ================================================================ 3. PLANNER
with tabs[2]:
    st.subheader("Next-edition plan: change budgets, see attendees move")
    st.caption("Measured from 2025 data: baseline identified, spend, registration rate, show-up rate. **Assumptions** (editable): elasticity, show-up boost, walk-ins, add-ons, capacity.")
    pcol = st.columns(3)
    if pcol[0].button("Load BASE preset (₹3.55L → ~3,100)"):
        S.save_plan(planner.preset_rows(T, "base")); S.set_setting("walkins", 150); S.set_setting("addon", 0); S.set_setting("tooling_cost", 15000); st.rerun()
    if pcol[1].button("Load STRETCH preset (₹4.15L → ~4,000)"):
        S.save_plan(planner.preset_rows(T, "stretch")); S.set_setting("walkins", 250); S.set_setting("addon", 170); S.set_setting("tooling_cost", 15000); st.rerun()
    plan_df = pd.DataFrame(S.plan())[["campaign_id", "budget", "elasticity", "show_boost"]]
    plan_df.insert(1, "campaign", plan_df.campaign_id.map(camp_names))
    edited = st.data_editor(plan_df, hide_index=True, use_container_width=True, disabled=["campaign_id", "campaign"],
                            column_config={"budget": st.column_config.NumberColumn("budget ₹", min_value=0, step=1000),
                                           "elasticity": st.column_config.NumberColumn(min_value=0.0, max_value=1.0, step=0.05),
                                           "show_boost": st.column_config.NumberColumn("show-up boost", min_value=0.0, max_value=0.4, step=0.01)})
    s1, s2, s3, s4, s5 = st.columns(5)
    walk = s1.number_input("Walk-ins", 0, 5000, int(S.get_setting("walkins", 150, float)))
    addon = s2.number_input("Stretch add-ons (attendees)", 0, 5000, int(S.get_setting("addon", 0, float)))
    cap = s3.number_input("Venue capacity (assumption)", 500, 50000, int(S.get_setting("capacity", 5000, float)))
    budget_cap = s4.number_input("Budget cap ₹ (channels + tooling)", 0, 5000000, 415000, step=10000)
    tool_cost = s5.number_input("Show-up tooling ₹", 0, 500000, int(S.get_setting("tooling_cost", 15000, float)), step=1000)
    rows_new = edited[["campaign_id", "budget", "elasticity", "show_boost"]].to_dict("records")
    res = planner.project(T, rows_new, walk, addon, cap, tool_cost)
    tbl = res["table"].copy()
    st.dataframe(tbl[["campaign_name", "base_spend", "budget", "proj_identified", "proj_registered", "proj_show_up", "proj_attended", "delta_attended", "cost_per_attendee"]].round(2),
                 hide_index=True, use_container_width=True)
    k = st.columns(4)
    k[0].metric("Projected attendees", f"{res['total_attendees']:,.0f}", f"{res['total_attendees'] - res['baseline_attendees']:+,.0f} vs last edition")
    k[1].metric("vs base target", f"{res['total_attendees'] - tb_:+,.0f}")
    k[2].metric("vs stretch target", f"{res['total_attendees'] - ts_:+,.0f}")
    k[3].metric("Budget incl. tooling / per attendee", f"₹{res['total_budget']:,.0f}", f"₹{res['cost_per_attendee']:,.0f}", delta_color="off")
    if not res["within_capacity"]:
        st.error(f"Projection exceeds capacity ({cap:,}). Cap attendees or raise capacity.")
    if res["total_budget"] > budget_cap:
        st.warning(f"Budget ₹{res['total_budget']:,.0f} exceeds the cap ₹{budget_cap:,.0f}.")
    if st.button("💾 Save plan", type="primary"):
        S.save_plan(rows_new); S.set_setting("walkins", walk); S.set_setting("addon", addon); S.set_setting("capacity", cap); S.set_setting("tooling_cost", tool_cost)
        st.success("Saved. Command Center and AI Analyst now use this plan."); st.rerun()
    with st.expander("Targets & model formula"):
        t1, t2 = st.columns(2)
        nb = t1.number_input("Base target", 0, 100000, int(tb_)); ns = t2.number_input("Stretch target", 0, 100000, int(ts_))
        if st.button("Save targets"):
            S.set_setting("target_base", nb); S.set_setting("target_stretch", ns); st.rerun()
        st.code("attendees_c = identified_2025_c × (budget_c / spend_2025_c)^elasticity_c × reg_rate_c × min(90%, show_up_c + boost_c)\n"
                "total = Σ attendees_c + walk-ins + add-ons", language="text")

# ================================================================ 4. EXECUTION
with tabs[3]:
    st.subheader("Execution: tasks, owners, deadlines")
    tasks = pd.DataFrame(S.tasks())
    today = dt.date.today().isoformat()
    if len(tasks):
        open_t = tasks[tasks.status != "done"]
        overdue = open_t[(open_t.due_date != "") & (open_t.due_date < today)]
        k = st.columns(4)
        k[0].metric("Open", len(open_t)); k[1].metric("Overdue", len(overdue)); k[2].metric("Blocked", int((tasks.status == "blocked").sum()))
        k[3].metric("Done", f"{(tasks.status == 'done').mean():.0%}")
    with st.expander("➕ Add task", expanded=not len(tasks)):
        a, b, c2, d = st.columns(4)
        title = a.text_input("Title"); owner = b.selectbox("Owner", owners + ["Other"]); camp = c2.selectbox("Campaign", [""] + list(camp_names), format_func=lambda x: camp_names.get(x, "—"))
        due_new = d.date_input("Due", dt.date.today() + dt.timedelta(days=7), key="task_due")
        prio = st.selectbox("Priority", store_mod.PRIORITIES, index=1); desc = st.text_input("Description")
        if st.button("Add task") and title:
            S.add_task(title, campaign_id=camp, owner=owner, due_date=due_new.isoformat(), priority=prio, description=desc)
            st.rerun()
    if len(tasks):
        view = tasks[["id", "title", "campaign_id", "idea", "owner", "due_date", "status", "priority", "source"]].copy()
        view["delete"] = False
        ed = st.data_editor(view, hide_index=True, use_container_width=True, disabled=["id", "source"], key="task_editor",
                            column_config={"status": st.column_config.SelectboxColumn(options=store_mod.STATUSES),
                                           "priority": st.column_config.SelectboxColumn(options=store_mod.PRIORITIES),
                                           "due_date": st.column_config.TextColumn("due (YYYY-MM-DD)")})
        if st.button("💾 Save task changes", type="primary"):
            n = 0
            for _, r in ed.iterrows():
                if r["delete"]:
                    S.delete_task(int(r["id"])); n += 1; continue
                old = view[view.id == r["id"]].iloc[0]
                diff = {c: r[c] for c in ["title", "campaign_id", "idea", "owner", "due_date", "status", "priority"] if r[c] != old[c]}
                if diff:
                    S.update_task(int(r["id"]), **{k2: ("" if pd.isna(v) else v) for k2, v in diff.items()}); n += 1
            st.success(f"{n} change(s) saved."); st.rerun()
        st.markdown("**Progress by idea**")
        prog = tasks.assign(done=tasks.status == "done").groupby("idea").agg(tasks=("id", "count"), done=("done", "sum"))
        st.dataframe(prog, use_container_width=True)
    with st.expander("Audit log (who changed what)"):
        st.dataframe(pd.DataFrame(S.logs(60)), hide_index=True, use_container_width=True)

# ================================================================ 5. AI ANALYST
with tabs[4]:
    st.subheader("AI Growth Analyst")
    st.caption("Answers come from tool calls over the live data, saved plan and tasks. Actions are proposals until you click Confirm.")
    if "chat" not in st.session_state:
        st.session_state.chat, st.session_state.props = [], []
    samples = ["Which campaigns should we scale, fix or cut, and why?",
               "Where is the biggest leak in the funnel?",
               "If we move ₹20k from Paid Social to College Partnerships, what happens to projected attendees?",
               "Which tasks are overdue and who owns them?",
               "What was the average ticket price? (tests honesty)"]
    sc_cols = st.columns(len(samples))
    clicked = None
    for i, s_ in enumerate(samples):
        if sc_cols[i].button(s_, key=f"smp{i}"):
            clicked = s_
    for msg in st.session_state.chat:
        with st.chat_message(msg["role"]):
            st.markdown(msg["content"])
            if msg.get("trace"):
                with st.expander(f"🔎 Evidence: {len(msg['trace'])} tool call(s)"):
                    for tr_ in msg["trace"]:
                        st.code(f"{tr_['tool']}({tr_['args']})", language="python")
                        st.json(tr_["result"], expanded=False)
    # pending proposals
    for i, p in list(enumerate(st.session_state.props)):
        with st.container(border=True):
            st.markdown(f"**Proposed action ({p['kind']}):** " + (
                f"{p['title']} · owner {p['owner']} · due {p['due_date']} · {p.get('priority', 'P2')}" if p["kind"] == "task" else
                f"set {p['campaign_id']} budget ₹{p['old_budget']:,.0f} → ₹{p['new_budget']:,.0f} (projected attendees {p['projected_attendee_change']:+,.1f})"))
            st.caption(p.get("rationale", ""))
            ok, no = st.columns(2)
            if ok.button("✅ Confirm", key=f"ok{i}"):
                st.toast(tools.apply_proposal(S, p)); st.session_state.props.pop(i); st.rerun()
            if no.button("Dismiss", key=f"no{i}"):
                st.session_state.props.pop(i); st.rerun()
    q = st.chat_input("Ask about performance, bottlenecks, budget moves, tasks…") or clicked
    if q:
        if not key:
            st.warning("Add a Groq API key in the sidebar (or GROQ_API_KEY secret).")
        else:
            st.session_state.chat.append({"role": "user", "content": q})
            ctx = (f"Dashboard as-of date: {as_of_ts.date()}. Today's date: {dt.date.today()}. Event {ev_start.date()}–{ev_end.date()}. "
                   f"Campaigns: {'; '.join(f'{k}={v}' for k, v in camp_names.items())}. Owners: {', '.join(owners)}.")
            hist = [{"role": x["role"], "content": x["content"]} for x in st.session_state.chat][-12:]
            with st.spinner("Analysing…"):
                out = chat.ask(key, hist, tb, ctx, model=model)
            st.session_state.chat.append({"role": "assistant", "content": out["answer"], "trace": out["trace"]})
            st.session_state.props.extend(out["proposals"])
            st.rerun()
    if st.button("Clear chat"):
        st.session_state.chat, st.session_state.props = [], []
        st.rerun()
