"""Load + clean the Attendee dataset (xlsx in the supplied format).

Rules taken from the dataset's "Read me" sheet:
  * exact repeated stable IDs are import retries -> deduplicate by ID
  * only person_type == 'external' counts toward attendee targets
  * only result == 'admitted' AND verification == 'verified' is real attendance
  * snapshots use the latest eligible version of each entity as of end of day IST
"""
from __future__ import annotations

import pandas as pd

SHEETS = {
    "Event": "event",
    "Targets": "targets",
    "Campaigns": "campaigns",
    "Daily Marketing": "daily",
    "People": "people",
    "Interest and Engagement": "interactions",
    "Registrations": "registrations",
    "Registration History": "history",
    "Check-ins": "checkins",
}
ID_KEYS = {
    "daily": "activity_id",
    "people": "person_id",
    "interactions": "interaction_id",
    "registrations": "registration_id",
    "history": "history_id",
    "checkins": "event_id",
}
REQUIRED_COLS = {
    "targets": ["effective_at", "identified_external_people_goal", "registration_goal",
                "unique_external_visitors_goal", "marketing_budget_inr"],
    "campaigns": ["campaign_id", "campaign_name", "channel", "owner_name"],
    "daily": ["campaign_id", "activity_date", "impressions", "clicks", "landing_page_sessions",
              "registration_starts", "marketing_spend_inr"],
    "people": ["person_id", "person_type", "first_seen_at", "first_campaign_id"],
    "interactions": ["person_id", "campaign_id", "occurred_at", "event_type"],
    "registrations": ["registration_id", "person_id", "campaign_id", "registered_at"],
    "history": ["registration_id", "person_id", "campaign_id", "effective_at", "status"],
    "checkins": ["person_id", "occurred_at", "result", "verification"],
}
UNATTRIBUTED = "UNATTR"


class DatasetError(ValueError):
    pass


def load(path_or_buffer) -> dict[str, pd.DataFrame]:
    """Read an Attendee-format workbook and return cleaned, deduplicated tables."""
    try:
        raw = pd.read_excel(path_or_buffer, sheet_name=None)
    except Exception as e:  # noqa: BLE001
        raise DatasetError(f"Could not read workbook: {e}") from e
    missing = [s for s in SHEETS if s not in raw]
    if missing:
        raise DatasetError(f"Workbook is missing sheets: {missing}")
    t: dict[str, pd.DataFrame] = {}
    for sheet, name in SHEETS.items():
        df = raw[sheet].copy()
        df.columns = [str(c).strip() for c in df.columns]
        bad = [c for c in REQUIRED_COLS.get(name, []) if c not in df.columns]
        if bad:
            raise DatasetError(f"Sheet '{sheet}' is missing columns {bad}")
        key = ID_KEYS.get(name)
        if key and key in df.columns:
            df = df.drop_duplicates(subset=key, keep="first")
        t[name] = df.reset_index(drop=True)
    # normalise types
    for name, cols in {
        "targets": ["effective_at"], "daily": ["activity_date"], "people": ["first_seen_at"],
        "interactions": ["occurred_at"], "registrations": ["registered_at"],
        "history": ["effective_at"], "checkins": ["occurred_at"],
    }.items():
        for c in cols:
            t[name][c] = pd.to_datetime(t[name][c])
    for c in ["impressions", "clicks", "reported_reach", "landing_page_sessions",
              "registration_starts", "marketing_spend_inr"]:
        if c in t["daily"].columns:
            t["daily"][c] = pd.to_numeric(t["daily"][c], errors="coerce").fillna(0)
    t["checkins"]["campaign_id"] = t["checkins"].get("campaign_id", pd.Series(dtype=object))
    for name in ("checkins", "people"):
        for c in ("campaign_id", "first_campaign_id"):
            if c in t[name].columns:
                t[name][c] = t[name][c].where(t[name][c].notna(), None)
    t["targets"] = t["targets"].sort_values("effective_at").reset_index(drop=True)
    return t


def date_bounds(t: dict[str, pd.DataFrame]) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    ev = t["event"].iloc[0]
    return (pd.Timestamp(ev["history_start"]), pd.Timestamp(ev["history_end"]),
            pd.Timestamp(ev["event_starts_at"]), pd.Timestamp(ev["event_ends_at"]))
