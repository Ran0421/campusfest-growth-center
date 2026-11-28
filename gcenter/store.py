"""Persistent store for everything EDITABLE (plan, settings, tasks, audit log).

Backends: SQLite (default, zero-config) or Supabase (set SUPABASE_URL + SUPABASE_KEY; run supabase_schema.sql once).
The historical dataset itself stays read-only in the original workbook.
"""
from __future__ import annotations

import datetime as dt
import os
import sqlite3
import threading

TABLES = {
    "plan": "campaign_id TEXT PRIMARY KEY, budget REAL, elasticity REAL, show_boost REAL, updated_at TEXT",
    "settings": "key TEXT PRIMARY KEY, value TEXT",
    "tasks": ("id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, description TEXT, campaign_id TEXT, idea TEXT, owner TEXT, "
              "due_date TEXT, status TEXT, priority TEXT, source TEXT, created_at TEXT, updated_at TEXT"),
    "log": "id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT, actor TEXT, action TEXT, detail TEXT",
}
KEYS = {"plan": "campaign_id", "settings": "key", "tasks": "id", "log": "id"}


def now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


class SQLiteBackend:
    kind = "SQLite (local file: resets when the cloud app restarts)"
    error = ""

    def __init__(self, path: str):
        os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.lock = threading.Lock()
        with self.lock:
            for n, cols in TABLES.items():
                self.conn.execute(f"CREATE TABLE IF NOT EXISTS {n} ({cols})")
            self.conn.commit()

    def select(self, table):
        with self.lock:
            return [dict(r) for r in self.conn.execute(f"SELECT * FROM {table}").fetchall()]

    def insert(self, table, row):
        keys = list(row)
        with self.lock:
            cur = self.conn.execute(f"INSERT INTO {table} ({','.join(keys)}) VALUES ({','.join('?' * len(keys))})",
                                    [row[k] for k in keys])
            self.conn.commit()
            return cur.lastrowid

    def update(self, table, key, fields):
        sets = ",".join(f"{k}=?" for k in fields)
        with self.lock:
            self.conn.execute(f"UPDATE {table} SET {sets} WHERE {KEYS[table]}=?", [*fields.values(), key])
            self.conn.commit()

    def upsert(self, table, row):
        keys = list(row)
        with self.lock:
            self.conn.execute(f"INSERT OR REPLACE INTO {table} ({','.join(keys)}) VALUES ({','.join('?' * len(keys))})",
                              [row[k] for k in keys])
            self.conn.commit()

    def delete(self, table, key):
        with self.lock:
            self.conn.execute(f"DELETE FROM {table} WHERE {KEYS[table]}=?", [key])
            self.conn.commit()


class SupabaseBackend:
    kind = "Supabase (persistent)"
    error = ""

    def __init__(self, url: str, key: str):
        from supabase import create_client  # imported lazily so SQLite mode needs no extra package
        self.c = create_client(url, key)
        for t in TABLES:  # fail early (and visibly) if keys are wrong or the schema was not created
            self.c.table(t).select("*").limit(1).execute()

    def select(self, table):
        return self.c.table(table).select("*").execute().data

    def insert(self, table, row):
        res = self.c.table(table).insert(row).execute().data
        return res[0].get("id") if res else None

    def update(self, table, key, fields):
        self.c.table(table).update(fields).eq(KEYS[table], key).execute()

    def upsert(self, table, row):
        self.c.table(table).upsert(row).execute()

    def delete(self, table, key):
        self.c.table(table).delete().eq(KEYS[table], key).execute()


def make_backend(url: str | None = None, key: str | None = None, path: str | None = None):
    url, key = url or os.getenv("SUPABASE_URL"), key or os.getenv("SUPABASE_KEY")
    if url and key:
        try:
            return SupabaseBackend(url, key)
        except Exception as e:  # noqa: BLE001  fall back so the app still runs, but remember why
            fb = SQLiteBackend(path or os.getenv("GC_DB", "data/growth.db"))
            fb.error = f"Supabase connection failed, using local SQLite: {str(e)[:200]}"
            return fb
    return SQLiteBackend(path or os.getenv("GC_DB", "data/growth.db"))


STATUSES = ["todo", "in_progress", "blocked", "done"]
PRIORITIES = ["P1", "P2", "P3"]


class Store:
    def __init__(self, backend):
        self.b = backend

    # ---- settings -------------------------------------------------------
    def settings(self) -> dict:
        return {r["key"]: r["value"] for r in self.b.select("settings")}

    def get_setting(self, k, default=None, cast=str):
        v = self.settings().get(k)
        try:
            return cast(v) if v is not None else default
        except (TypeError, ValueError):
            return default

    def set_setting(self, k, v):
        self.b.upsert("settings", {"key": k, "value": str(v)})

    # ---- plan -----------------------------------------------------------
    def plan(self) -> list[dict]:
        return sorted(self.b.select("plan"), key=lambda r: r["campaign_id"])

    def save_plan(self, rows, actor="user"):
        for r in rows:
            self.b.upsert("plan", {"campaign_id": r["campaign_id"], "budget": float(r["budget"]),
                                   "elasticity": float(r["elasticity"]), "show_boost": float(r["show_boost"]), "updated_at": now()})
        self.log(actor, "plan_saved", f"{len(rows)} channels, total budget {sum(float(r['budget']) for r in rows):,.0f}")

    # ---- tasks ----------------------------------------------------------
    def tasks(self) -> list[dict]:
        return sorted(self.b.select("tasks"), key=lambda r: (r["status"] == "done", r.get("due_date") or "9999", r["id"]))

    def add_task(self, title, campaign_id="", idea="", owner="", due_date="", priority="P2", description="",
                 status="todo", source="manual", actor="user"):
        tid = self.b.insert("tasks", {"title": title, "description": description, "campaign_id": campaign_id, "idea": idea,
                                      "owner": owner, "due_date": str(due_date or ""), "status": status, "priority": priority,
                                      "source": source, "created_at": now(), "updated_at": now()})
        self.log(actor, "task_created", f"#{tid} {title} (owner={owner}, due={due_date}, source={source})")
        return tid

    def update_task(self, tid, actor="user", **fields):
        fields["updated_at"] = now()
        self.b.update("tasks", tid, fields)
        self.log(actor, "task_updated", f"#{tid} {fields}")

    def delete_task(self, tid, actor="user"):
        self.b.delete("tasks", tid)
        self.log(actor, "task_deleted", f"#{tid}")

    # ---- log ------------------------------------------------------------
    def log(self, actor, action, detail=""):
        self.b.insert("log", {"ts": now(), "actor": actor, "action": action, "detail": detail})

    def logs(self, n=50):
        return sorted(self.b.select("log"), key=lambda r: r["id"], reverse=True)[:n]
