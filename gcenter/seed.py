"""First-run seeding of plan, settings and starter tasks (all editable in the app)."""
from __future__ import annotations

import datetime as dt

from . import planner

DEFAULT_SETTINGS = {
    "plan_event_date": "2027-04-10",      # next edition start (editable); tasks are scheduled as T-minus weeks
    "target_base": 3100, "target_stretch": 4000,
    "walkins": 150, "addon": 0, "capacity": 5000,
    "assumed_show_up": 0.69, "tooling_cost": 15000,
}
IDEAS = {"1": "Show-Up Engine", "2": "College Partnership Hubs", "3": "Referral Flywheel", "4": "Ambassadors 2.0",
         "5": "Search & Community Nurture", "R": "Fix/Cut Paid & Creators"}
# (title, campaign_id, idea, owner, weeks_before_event, priority, description)
SEED_TASKS = [
    ("Build 7d/48h/2h WhatsApp+email reminder sequence", "C01", "1", "Arjun Verma", 10, "P1", "Reminders for every confirmed registrant; track open and reply rates."),
    ("QR pass + waitlist auto-backfill", "C01", "1", "Arjun Verma", 8, "P1", "Release no-show seats to waitlist 24h before the event."),
    ("A/B test reminder timing on half of confirmed cohort", "C01", "1", "Arjun Verma", 4, "P2", "Scale only if confirmed->attended lifts >= 5 pts."),
    ("Sign 5 pilot Bengaluru college clubs for squad registration", "C04", "2", "Meera Iyer", 12, "P1", "Group registration link per club; target 60 registrations per club."),
    ("Launch college-vs-college leaderboard", "C04", "2", "Meera Iyer", 8, "P2", "Public leaderboard drives peer competition."),
    ("Referral 'bring 3 friends' group-pass mechanics", "C05", "3", "Dev Malhotra", 9, "P1", "Unique invite links; early-bird access unlocked at 3 confirmed friends."),
    ("Ambassador tiers + per-college registration targets", "C01", "4", "Meera Iyer", 11, "P2", "Bronze/Silver/Gold rewards tied to confirmed registrations."),
    ("Cut Paid Social to retargeting only; release Rs 23k", "C02", "R", "Arjun Verma", 10, "P1", "Re-aim spend at people who already clicked or started a registration."),
    ("Micro-creator test with traffic-proof gate", "C03", "R", "Nisha Rao", 9, "P2", "Pay only creators who show >= 40 landing sessions per Rs 1k in a trial post."),
    ("SEO + FAQ pages for 'festival Bengaluru' queries", "C06", "5", "Arjun Verma", 11, "P2", "Convert information-seekers; track landing->registration."),
    ("Community drip with opt-out guardrail (max 2 emails/week)", "C07", "5", "Nisha Rao", 9, "P2", "Pause a community if opt-out rate exceeds 6% (2025 Community level: 4.0%)."),
]


def ensure_seed(store, t) -> None:
    for k, v in DEFAULT_SETTINGS.items():
        if k not in store.settings():
            store.set_setting(k, v)
    if not store.plan():
        store.save_plan(planner.preset_rows(t, "base"), actor="system")
    if not store.tasks():
        ev = dt.date.fromisoformat(store.get_setting("plan_event_date", DEFAULT_SETTINGS["plan_event_date"]))
        valid = set(t["campaigns"].campaign_id)
        for title, cid, idea, owner, wk, pr, desc in SEED_TASKS:
            store.add_task(title, campaign_id=cid if cid in valid else "", idea=IDEAS[idea], owner=owner,
                           due_date=(ev - dt.timedelta(weeks=wk)).isoformat(), priority=pr, description=desc,
                           source="seed", actor="system")
