"""Funnel, targets-vs-actuals, campaign scorecard, diagnosis and projection.

Every function takes `as_of` (a date, meaning END of that day IST) so no later outcome leaks into an
earlier snapshot. Definitions (documented in README):
  identified  = distinct external people first seen <= as_of, credited to first_campaign_id
  registered  = distinct external people with a registration <= as_of, credited to registration.campaign_id
  confirmed   = registered people whose latest status version <= as_of is 'confirmed'
  attended    = distinct external people with an admitted+verified check-in <= as_of, credited to
                check-in campaign_id (blank = unattributed walk-in)
  spend       = sum of net posted daily marketing spend <= as_of
"""
from __future__ import annotations

import numpy as np
import pandas as pd

from .data import UNATTRIBUTED, date_bounds

STAGES = ["identified", "registered", "confirmed", "attended"]


def eod(as_of) -> pd.Timestamp:
    return pd.Timestamp(as_of).normalize() + pd.Timedelta(days=1) - pd.Timedelta(seconds=1)


def _ext_ids(t) -> set:
    p = t["people"]
    return set(p.loc[p.person_type == "external", "person_id"])


def active_targets(t, as_of) -> dict:
    tg = t["targets"]
    cur = tg[tg.effective_at <= eod(as_of)]
    if cur.empty:
        return {}
    r = cur.iloc[-1]
    return {
        "target_version": r.get("target_version"),
        "effective_at": str(r["effective_at"]),
        "identified_goal": float(r["identified_external_people_goal"]),
        "registration_goal": float(r["registration_goal"]),
        "attendee_goal": float(r["unique_external_visitors_goal"]),
        "budget_inr": float(r["marketing_budget_inr"]),
    }


def _latest_status(t, as_of) -> pd.DataFrame:
    h = t["history"]
    h = h[h.effective_at <= eod(as_of)]
    return h.sort_values(["effective_at", "history_id"]).groupby("registration_id").tail(1)


def person_table(t, as_of) -> pd.DataFrame:
    """One row per external person with stage flags as of the snapshot."""
    e = eod(as_of)
    ext = _ext_ids(t)
    p = t["people"]
    p = p[(p.person_type == "external") & (p.first_seen_at <= e)][["person_id", "first_campaign_id"]].copy()
    p["campaign_id"] = p.first_campaign_id.fillna(UNATTRIBUTED)

    r = t["registrations"]
    r = r[(r.registered_at <= e) & r.person_id.isin(ext)]
    r_first = r.sort_values("registered_at").groupby("person_id").head(1)[["person_id", "campaign_id"]]
    r_first = r_first.rename(columns={"campaign_id": "reg_campaign_id"})
    r_first["registered"] = True

    ls = _latest_status(t, as_of)
    ls = ls[ls.person_id.isin(ext)]
    conf = ls[ls.status == "confirmed"].person_id.drop_duplicates()
    c = t["checkins"]
    c = c[(c.occurred_at <= e) & (c.result == "admitted") & (c.verification == "verified") & c.person_id.isin(ext)]
    c_first = c.sort_values("occurred_at").groupby("person_id").head(1)[["person_id", "campaign_id"]]
    c_first = c_first.rename(columns={"campaign_id": "att_campaign_id"})
    c_first["attended"] = True

    df = p.merge(r_first, on="person_id", how="left").merge(c_first, on="person_id", how="left")
    # people who show up but were never "identified" earlier (event access) still count as attended
    missing = c_first[~c_first.person_id.isin(df.person_id)]
    if len(missing):
        add = missing.copy()
        add["first_campaign_id"] = None
        add["campaign_id"] = UNATTRIBUTED
        df = pd.concat([df, add], ignore_index=True)
    df["registered"] = df["registered"].fillna(False).astype(bool)
    df["attended"] = df["attended"].fillna(False).astype(bool)
    df["confirmed"] = df.person_id.isin(set(conf))
    df["reg_campaign_id"] = df.reg_campaign_id.fillna(df.campaign_id)
    df["att_campaign_id"] = df.att_campaign_id.where(df.att_campaign_id.notna(), None)
    df["att_campaign_id"] = df.att_campaign_id.fillna(
        df.reg_campaign_id.where(df.registered, UNATTRIBUTED))
    return df


def funnel_totals(t, as_of) -> dict:
    pt = person_table(t, as_of)
    d = t["daily"]
    d = d[d.activity_date <= pd.Timestamp(as_of).normalize()]
    return {
        "as_of": str(pd.Timestamp(as_of).date()),
        "anon_impressions": int(d.impressions.sum()),
        "anon_clicks": int(d.clicks.sum()),
        "anon_landing_sessions": int(d.landing_page_sessions.sum()),
        "anon_registration_starts": int(d.registration_starts.sum()),
        "identified": int(len(pt)),
        "registered": int(pt.registered.sum()),
        "confirmed": int(pt.confirmed.sum()),
        "attended": int(pt.attended.sum()),
        "spend_inr": int(d.marketing_spend_inr.sum()),
    }


def campaign_table(t, as_of) -> pd.DataFrame:
    """Per-campaign funnel + efficiency metrics."""
    pt = person_table(t, as_of)
    camps = t["campaigns"][["campaign_id", "campaign_name", "channel", "owner_name"]].copy()
    camps = pd.concat([camps, pd.DataFrame([{
        "campaign_id": UNATTRIBUTED, "campaign_name": "Unattributed / walk-in",
        "channel": "walk_in", "owner_name": "-"}])], ignore_index=True)
    e = pd.Timestamp(as_of).normalize()
    d = t["daily"][t["daily"].activity_date <= e]
    ds = d.groupby("campaign_id").agg(
        impressions=("impressions", "sum"), clicks=("clicks", "sum"),
        sessions=("landing_page_sessions", "sum"), reg_starts=("registration_starts", "sum"),
        spend=("marketing_spend_inr", "sum"))
    out = camps.set_index("campaign_id").join(ds).fillna({c: 0 for c in ds.columns})
    out["identified"] = pt.groupby("campaign_id").size()
    out["registered"] = pt[pt.registered].groupby("reg_campaign_id").size()
    out["confirmed"] = pt[pt.confirmed].groupby("reg_campaign_id").size()
    out["attended"] = pt[pt.attended].groupby("att_campaign_id").size()
    for c in STAGES:
        out[c] = out[c].fillna(0).astype(int)
    # opt-outs among identified people
    i = t["interactions"]
    i = i[(i.occurred_at <= eod(as_of)) & (i.event_type == "opted_out")]
    out["opted_out"] = i.drop_duplicates("person_id").groupby("campaign_id").size().reindex(out.index).fillna(0).astype(int)
    out = out.reset_index()
    sd = lambda a, b: np.where(b > 0, a / b.replace(0, np.nan), np.nan)  # noqa: E731
    out["reg_rate"] = sd(out.registered, out.identified)
    out["confirm_rate"] = sd(out.confirmed, out.registered)
    out["show_up_rate"] = sd(out.attended, out.registered)
    out["attend_of_confirmed"] = sd(out.attended, out.confirmed)
    out["optout_rate"] = sd(out.opted_out, out.identified)
    out["cost_per_identified"] = sd(out.spend, out.identified)
    out["cost_per_registration"] = sd(out.spend, out.registered)
    out["cost_per_attendee"] = sd(out.spend, out.attended)
    out["click_to_session"] = sd(out.sessions, out.clicks)
    return out


def scorecard(t, as_of) -> pd.DataFrame:
    """Campaign table + bottleneck diagnosis + scale/fix/hold/cut recommendation.

    Thresholds are RELATIVE to the portfolio so they adapt when data changes:
      efficiency = cost/attendee after the event, else cost/registration
      quality    = show-up rate after the event, else confirmation rate
    """
    df = campaign_table(t, as_of)
    _, _, ev_start, _ = date_bounds(t)
    post_event = eod(as_of) >= ev_start + pd.Timedelta(days=2)
    df = df[df.campaign_id != UNATTRIBUTED].copy()
    active = df[df.spend > 0].copy()
    if post_event:
        eff_col, q_col, eff_name, q_name = "cost_per_attendee", "show_up_rate", "cost/attendee", "show-up rate"
    else:
        eff_col, q_col, eff_name, q_name = "cost_per_registration", "confirm_rate", "cost/registration", "confirmation rate"
    med_eff = active[eff_col].median()
    port = {
        "reg_rate": active.registered.sum() / max(active.identified.sum(), 1),
        "confirm_rate": active.confirmed.sum() / max(active.registered.sum(), 1),
        "show_up_rate": active.attended.sum() / max(active.registered.sum(), 1),
    }
    avg_q = port[q_col]

    def decide(r):
        if r.spend <= 0 or pd.isna(r[eff_col]):
            return "WATCH", "No spend / insufficient data yet"
        eff, q = r[eff_col], r[q_col]
        if pd.isna(q):
            return "WATCH", f"{q_name} not measurable yet"
        if eff <= 0.9 * med_eff and q >= avg_q:
            return "SCALE", f"{eff_name} {eff:,.0f} <= 0.9x median ({med_eff:,.0f}) and {q_name} {q:.0%} >= portfolio {avg_q:.0%}"
        if eff >= 1.5 * med_eff and q < avg_q:
            return "CUT", f"{eff_name} {eff:,.0f} >= 1.5x median ({med_eff:,.0f}) and {q_name} {q:.0%} < portfolio {avg_q:.0%}"
        if q < 0.9 * avg_q or eff >= 1.25 * med_eff:
            return "FIX", f"{eff_name} {eff:,.0f} vs median {med_eff:,.0f}; {q_name} {q:.0%} vs portfolio {avg_q:.0%}"
        return "HOLD", f"{eff_name} {eff:,.0f} vs median {med_eff:,.0f}; {q_name} {q:.0%} vs portfolio {avg_q:.0%}"

    def bottleneck(r):
        stages = [("identified->registered", "reg_rate", "reg_rate"), ("registered->confirmed", "confirm_rate", "confirm_rate")]
        if post_event:
            stages.append(("registered->attended", "show_up_rate", "show_up_rate"))
        worst, gap = None, 0.0
        for name, col, pk in stages:
            if pd.isna(r[col]) or port[pk] <= 0:
                continue
            g = 1 - r[col] / port[pk]
            if g > gap:
                worst, gap = name, g
        return (f"{worst} ({gap:.0%} below portfolio)" if worst and gap > 0.05 else "none material")

    df[["action", "action_reason"]] = df.apply(lambda r: pd.Series(decide(r)), axis=1)
    df["bottleneck"] = df.apply(bottleneck, axis=1)
    df.attrs["basis"] = {"post_event": post_event, "efficiency_metric": eff_name, "quality_metric": q_name,
                         "median_efficiency": float(med_eff), "portfolio_quality": float(avg_q)}
    return df


def daily_trend(t, as_of) -> pd.DataFrame:
    """Cumulative identified / registered / attended per day up to as_of."""
    start, end, *_ = date_bounds(t)
    days = pd.date_range(start.normalize(), min(pd.Timestamp(as_of).normalize(), end.normalize()))
    ext = _ext_ids(t)
    p = t["people"]; p = p[p.person_type == "external"]
    r = t["registrations"]; r = r[r.person_id.isin(ext)].sort_values("registered_at").drop_duplicates("person_id")
    c = t["checkins"]; c = c[(c.result == "admitted") & (c.verification == "verified") & c.person_id.isin(ext)]
    c = c.sort_values("occurred_at").drop_duplicates("person_id")
    d = t["daily"].groupby("activity_date").marketing_spend_inr.sum()
    rows = []
    for day in days:
        e = eod(day)
        rows.append({"date": day, "identified": int((p.first_seen_at <= e).sum()),
                     "registered": int((r.registered_at <= e).sum()),
                     "attended": int((c.occurred_at <= e).sum()),
                     "spend": float(d[d.index <= day].sum())})
    return pd.DataFrame(rows)


def projection(t, as_of, assumed_show_up: float = 0.69, window_days: int = 14) -> dict:
    """Run-rate projection of final registrations/attendance. An ESTIMATE, labelled as such."""
    _, _, ev_start, ev_end = date_bounds(t)
    cur = funnel_totals(t, as_of)
    if eod(as_of) >= ev_end:
        return {"mode": "actual", "projected_registered": cur["registered"], "projected_attended": cur["attended"],
                "basis": "Event is over; these are actuals."}
    days_left = max((ev_start.normalize() - pd.Timestamp(as_of).normalize()).days, 0)
    past = funnel_totals(t, pd.Timestamp(as_of) - pd.Timedelta(days=window_days))
    rate = max(cur["registered"] - past["registered"], 0) / window_days
    proj_reg = cur["registered"] + rate * days_left
    proj_att = proj_reg * assumed_show_up
    return {"mode": "projection", "days_to_event": days_left, "recent_regs_per_day": round(rate, 1),
            "projected_registered": int(round(proj_reg)), "projected_attended": int(round(proj_att)),
            "assumed_show_up": assumed_show_up,
            "basis": f"registrations + last-{window_days}-day run-rate x days left; x assumed show-up {assumed_show_up:.0%} (assumption)"}


def targets_vs_actuals(t, as_of) -> pd.DataFrame:
    tg, f = active_targets(t, as_of), funnel_totals(t, as_of)
    if not tg:
        return pd.DataFrame()
    rows = [("Identified external people", f["identified"], tg["identified_goal"]),
            ("Registered people", f["registered"], tg["registration_goal"]),
            ("Verified attendees", f["attended"], tg["attendee_goal"]),
            ("Marketing spend (INR, cap)", f["spend_inr"], tg["budget_inr"])]
    df = pd.DataFrame(rows, columns=["metric", "actual", "target"])
    df["pct_of_target"] = df.actual / df.target
    df["gap"] = df.target - df.actual
    return df
