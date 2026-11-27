"""Next-edition funnel model (the Slide 1 model, live and editable).

attendees_c = identified_2025_c * (budget_c / spend_2025_c) ** elasticity_c * reg_rate_c * min(cap, show_up_c + boost_c)
total       = sum(attendees_c) + walk-ins + stretch add-ons          (then compared with venue capacity)
All elasticities / boosts / walk-ins / add-ons / capacity are ASSUMPTIONS; reg_rate, show_up, baseline spend and
baseline identified are measured from the supplied 2025 data.
"""
from __future__ import annotations

import pandas as pd

from .metrics import campaign_table
from .data import UNATTRIBUTED, date_bounds

DEFAULT_ELASTICITY = {"C01": .80, "C02": .60, "C03": .50, "C04": .85, "C05": .70, "C06": .50, "C07": .60}
SHOW_UP_CAP = 0.90
PRESETS = {
    "base": {"budget": {"C01": 62000, "C02": 70000, "C03": 35000, "C04": 65000, "C05": 40000, "C06": 28000, "C07": 40000},
             "boost": {"default": .06, "C02": .10, "C03": .10}, "walkins": 150, "addon": 0},
    "stretch": {"budget": {"C01": 75000, "C02": 65000, "C03": 30000, "C04": 85000, "C05": 55000, "C06": 40000, "C07": 50000},
                "boost": {"default": .10, "C02": .18, "C03": .18}, "walkins": 250, "addon": 170},
}


def baseline(t) -> pd.DataFrame:
    _, end, *_ = date_bounds(t)
    ct = campaign_table(t, end)
    ct = ct[(ct.campaign_id != UNATTRIBUTED)]
    b = ct[["campaign_id", "campaign_name", "identified", "registered", "attended", "spend", "reg_rate", "show_up_rate"]].copy()
    b = b.rename(columns={"identified": "base_identified", "registered": "base_registered", "attended": "base_attended",
                          "spend": "base_spend", "show_up_rate": "base_show_up"})
    return b.reset_index(drop=True)


def baseline_walkins(t) -> int:
    _, end, *_ = date_bounds(t)
    ct = campaign_table(t, end)
    return int(ct.loc[ct.campaign_id == UNATTRIBUTED, "attended"].sum())


def preset_rows(t, name: str) -> list[dict]:
    """Return plan rows (campaign_id, budget, elasticity, show_boost) for a preset, tolerant of changed campaign IDs."""
    p, b = PRESETS[name], baseline(t)
    rows = []
    for _, r in b.iterrows():
        cid = r.campaign_id
        rows.append({"campaign_id": cid, "budget": float(p["budget"].get(cid, r.base_spend)),
                     "elasticity": DEFAULT_ELASTICITY.get(cid, 0.6),
                     "show_boost": float(p["boost"].get(cid, p["boost"]["default"]))})
    return rows


def project(t, rows: list[dict], walkins: float = 150, addon: float = 0, capacity: float = 5000, tooling: float = 0) -> dict:
    b = baseline(t).set_index("campaign_id")
    out = []
    for r in rows:
        cid = r["campaign_id"]
        if cid not in b.index:
            continue
        x = b.loc[cid]
        ratio = (r["budget"] / x.base_spend) if x.base_spend > 0 else 1.0
        ident = x.base_identified * (max(ratio, 0) ** r["elasticity"])
        reg = ident * (x.reg_rate if pd.notna(x.reg_rate) else 0)
        show = min(SHOW_UP_CAP, (x.base_show_up if pd.notna(x.base_show_up) else 0) + r["show_boost"])
        att = reg * show
        out.append({"campaign_id": cid, "campaign_name": x.campaign_name, "budget": r["budget"], "base_spend": x.base_spend,
                    "proj_identified": ident, "proj_registered": reg, "proj_show_up": show, "proj_attended": att,
                    "base_attended": x.base_attended, "delta_attended": att - x.base_attended,
                    "cost_per_attendee": r["budget"] / att if att else float("nan")})
    df = pd.DataFrame(out)
    total = float(df.proj_attended.sum() + walkins + addon) if len(df) else 0.0
    channel = float(df.budget.sum()) if len(df) else 0.0
    spend = channel + float(tooling)          # channel spend + show-up tooling (WhatsApp/SMS/QR), shown separately
    return {"table": df, "channel_budget": channel, "tooling_cost": float(tooling), "channel_attendees": float(df.proj_attended.sum()) if len(df) else 0.0,
            "walkins": walkins, "addon": addon, "total_attendees": total, "total_budget": spend,
            "cost_per_attendee": spend / total if total else float("nan"),
            "capacity": capacity, "within_capacity": total <= capacity,
            "baseline_attendees": int(b.base_attended.sum() + baseline_walkins(t))}
