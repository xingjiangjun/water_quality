"""SQLite persistence for the runtime shadow-operation loop.

The store keeps API payloads as JSON for forward compatibility while indexing the
fields used by paging, filtering and time alignment. Existing JSON files are
imported once and retained on disk as recovery copies.
"""
from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


_STORES: dict[str, "RuntimeStore"] = {}
_STORES_LOCK = threading.Lock()


def get_store(root: Path) -> "RuntimeStore":
    key = str(root.resolve())
    with _STORES_LOCK:
        store = _STORES.get(key)
        if store is None:
            store = RuntimeStore(root)
            _STORES[key] = store
        return store


class RuntimeStore:
    def __init__(self, root: Path):
        self.root = root
        self.db_path = root / "runtime.db"
        self._lock = threading.RLock()
        self._initialize()

    def _connect(self) -> sqlite3.Connection:
        self.root.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA synchronous=FULL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=30000")
        return conn

    def _initialize(self) -> None:
        with self._lock, self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS metadata (
                    key TEXT PRIMARY KEY,
                    value_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS cycles (
                    cycle_id TEXT PRIMARY KEY,
                    sample_time TEXT,
                    image_time TEXT,
                    target_time TEXT,
                    status TEXT NOT NULL,
                    updated_at TEXT,
                    data_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_cycles_sample_time ON cycles(sample_time DESC);
                CREATE INDEX IF NOT EXISTS idx_cycles_status_time ON cycles(status, sample_time DESC);
                CREATE TABLE IF NOT EXISTS predictions (
                    prediction_id TEXT PRIMARY KEY,
                    cycle_id TEXT NOT NULL,
                    sample_time TEXT,
                    model_name TEXT,
                    source TEXT,
                    predicted_turbidity REAL,
                    data_json TEXT NOT NULL,
                    FOREIGN KEY(cycle_id) REFERENCES cycles(cycle_id) ON DELETE CASCADE
                );
                CREATE INDEX IF NOT EXISTS idx_predictions_time ON predictions(sample_time DESC);
                CREATE INDEX IF NOT EXISTS idx_predictions_cycle ON predictions(cycle_id);
                CREATE TABLE IF NOT EXISTS alarms (
                    id TEXT PRIMARY KEY,
                    kind TEXT,
                    severity TEXT,
                    message TEXT,
                    cycle_id TEXT,
                    status TEXT NOT NULL,
                    created_at TEXT,
                    resolved_at TEXT,
                    resolved_by TEXT,
                    resolution_note TEXT,
                    actual_dosage REAL,
                    data_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_alarms_status_time ON alarms(status, created_at DESC);
                CREATE INDEX IF NOT EXISTS idx_alarms_cycle ON alarms(cycle_id);
                CREATE TABLE IF NOT EXISTS runtime_events (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    dedupe_key TEXT NOT NULL UNIQUE,
                    event_type TEXT NOT NULL,
                    event_time TEXT NOT NULL,
                    cycle_id TEXT,
                    source TEXT,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_events_type_time ON runtime_events(event_type, event_time DESC);
                CREATE INDEX IF NOT EXISTS idx_events_cycle ON runtime_events(cycle_id);
                CREATE INDEX IF NOT EXISTS idx_events_instant ON runtime_events(event_type, julianday(event_time));
                CREATE TABLE IF NOT EXISTS human_actions (
                    action_id TEXT PRIMARY KEY,
                    cycle_id TEXT,
                    actual_applied_at TEXT,
                    expected_result_at TEXT,
                    recorded_at TEXT NOT NULL,
                    data_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_actions_recorded ON human_actions(recorded_at DESC);
                """
            )
            migrated = conn.execute("SELECT 1 FROM metadata WHERE key='legacy_json_migrated_v1'").fetchone()
            if not migrated:
                self._migrate_legacy_json(conn)

    @staticmethod
    def _json(value: Any) -> str:
        return json.dumps(value, ensure_ascii=False, separators=(",", ":"), default=str)

    @staticmethod
    def _loads(value: str) -> Any:
        return json.loads(value)

    def _read_legacy(self, name: str, default: Any) -> Any:
        path = self.root / name
        try:
            return json.loads(path.read_text(encoding="utf-8")) if path.exists() else default
        except (OSError, ValueError):
            return default

    def _migrate_legacy_json(self, conn: sqlite3.Connection) -> None:
        config = self._read_legacy("config.json", None)
        if isinstance(config, dict):
            self._set_metadata(conn, "config", config)
        cycles = self._read_legacy("cycles.json", {})
        if isinstance(cycles, dict):
            for cycle in cycles.values():
                if isinstance(cycle, dict) and cycle.get("cycle_id"):
                    self._save_cycle(conn, cycle)
        alarms = self._read_legacy("alarms.json", [])
        if isinstance(alarms, list):
            for alarm in alarms:
                if isinstance(alarm, dict) and alarm.get("id"):
                    self._save_alarm(conn, alarm)
        self._set_metadata(conn, "legacy_json_migrated_v1", {
            "migrated_at": datetime.now(timezone.utc).isoformat(),
            "cycles": len(cycles) if isinstance(cycles, dict) else 0,
            "alarms": len(alarms) if isinstance(alarms, list) else 0,
            "legacy_files_retained": True,
        })

    def _set_metadata(self, conn: sqlite3.Connection, key: str, value: Any) -> None:
        conn.execute(
            "INSERT INTO metadata(key,value_json,updated_at) VALUES(?,?,?) "
            "ON CONFLICT(key) DO UPDATE SET value_json=excluded.value_json, updated_at=excluded.updated_at",
            (key, self._json(value), datetime.now(timezone.utc).isoformat()),
        )

    def get_config(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT value_json FROM metadata WHERE key='config'").fetchone()
        return self._loads(row["value_json"]) if row else {}

    def save_config(self, value: dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            self._set_metadata(conn, "config", value)

    def _save_cycle(self, conn: sqlite3.Connection, cycle: dict[str, Any]) -> None:
        cid = str(cycle["cycle_id"])
        conn.execute(
            "INSERT INTO cycles(cycle_id,sample_time,image_time,target_time,status,updated_at,data_json) "
            "VALUES(?,?,?,?,?,?,?) ON CONFLICT(cycle_id) DO UPDATE SET "
            "sample_time=excluded.sample_time,image_time=excluded.image_time,target_time=excluded.target_time,"
            "status=excluded.status,updated_at=excluded.updated_at,data_json=excluded.data_json",
            (cid, cycle.get("sample_time"), cycle.get("image_time"), cycle.get("target_time"),
             cycle.get("status") or "collecting", cycle.get("updated_at"), self._json(cycle)),
        )
        conn.execute("DELETE FROM predictions WHERE cycle_id=?", (cid,))
        for index, prediction in enumerate(cycle.get("predictions") or []):
            prediction = dict(prediction)
            pid = prediction.get("prediction_id") or f"{cid}::{prediction.get('sample_time', index)}::{index}"
            prediction["prediction_id"] = pid
            conn.execute(
                "INSERT INTO predictions(prediction_id,cycle_id,sample_time,model_name,source,predicted_turbidity,data_json) VALUES(?,?,?,?,?,?,?)",
                (pid, cid, prediction.get("sample_time") or cycle.get("sample_time"), prediction.get("model_name"),
                 prediction.get("source"), prediction.get("predicted_turbidity"), self._json(prediction)),
            )

    def save_cycle(self, cycle: dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            self._save_cycle(conn, cycle)

    def save_action(self, cycle: dict[str, Any], action: dict[str, Any], alarm: dict[str, Any] | None = None) -> None:
        """原报警关联、独立动作记录与事件在同一事务保存。"""
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            latest = conn.execute("SELECT data_json FROM cycles WHERE cycle_id=?", (cycle["cycle_id"],)).fetchone()
            if latest:
                merged = self._loads(latest[0])
                merged.update(human_action=action, updated_at=action["recorded_at"])
                cycle.update(merged)
            if alarm is not None:
                latest_alarm = conn.execute("SELECT data_json FROM alarms WHERE id=?", (alarm["id"],)).fetchone()
                if latest_alarm:
                    current = self._loads(latest_alarm[0])
                    if current.get("status") == "resolved":
                        alarm.clear()
                        alarm.update(current)
                        return  # A racing second acknowledgement must not create a second action.
                    for key in ("condition_status", "condition_updated_at", "latest_value", "latest_cycle_id", "consecutive_count", "message"):
                        if key in current:
                            alarm[key] = current[key]
            self._save_cycle(conn, cycle)
            conn.execute(
                "INSERT INTO human_actions VALUES(?,?,?,?,?,?)",
                (action["action_id"], cycle["cycle_id"], action.get("actual_applied_at"),
                 action.get("expected_result_at"), action["recorded_at"], self._json(action)),
            )
            conn.execute(
                "INSERT INTO runtime_events(dedupe_key,event_type,event_time,cycle_id,source,payload_json,created_at) VALUES(?,?,?,?,?,?,?)",
                (action["action_id"], "human_action", action.get("actual_applied_at") or action["recorded_at"],
                 cycle["cycle_id"], action.get("source"), self._json(action), action["recorded_at"]),
            )
            if alarm is not None:
                self._save_alarm(conn, alarm)

    def list_actions_page(self, page: int, page_size: int) -> dict[str, Any]:
        from datetime import timedelta

        with self._lock, self._connect() as conn:
            total = conn.execute("SELECT COUNT(*) FROM human_actions").fetchone()[0]
            rows = conn.execute("SELECT data_json FROM human_actions ORDER BY recorded_at DESC,rowid DESC LIMIT ? OFFSET ?", (page_size, (page-1)*page_size)).fetchall()
            items = []
            for row in rows:
                action = self._loads(row["data_json"])
                action["association_status"] = "missing_application_time"
                action["observed_effluent"] = None
                if action.get("expected_result_at"):
                    start = datetime.fromisoformat(action["expected_result_at"]).replace(second=0, microsecond=0)
                    end = start + timedelta(minutes=1)
                    if action.get("shadow_scope"):
                        matched = conn.execute(
                            "SELECT payload FROM shadow_events WHERE scope=? AND kind='effluent' AND event_time>=? AND event_time<? ORDER BY event_time DESC,received_at DESC LIMIT 1",
                            (action["shadow_scope"], start.isoformat(), end.isoformat()),
                        ).fetchone()
                        value = self._loads(matched[0]) if matched else None
                        reading = (value.get("values") or {}).get("value") if value else None
                        action["association_status"] = "observed" if isinstance(reading, (float, int)) and reading >= 0 else "awaiting_measurement"
                        if action["association_status"] == "observed":
                            action["observed_effluent"] = {"timestamp": value["event_time"], "value": reading, "source": value["source"]}
                        items.append(action)
                        continue
                    observations = conn.execute(
                        "SELECT payload_json FROM runtime_events WHERE event_type='effluent' AND julianday(event_time)>=julianday(?) AND julianday(event_time)<julianday(?) ORDER BY julianday(event_time),id",
                        (start.isoformat(), end.isoformat()),
                    ).fetchall()
                    action["association_status"] = "awaiting_measurement"
                    for observation in observations:
                        value = self._loads(observation["payload_json"])
                        source = str(value.get("source") or "")
                        simulated = any(token in source for token in ("simulation", "demo", "replay"))
                        if simulated != action.get("is_simulation", False):
                            continue
                        action["observed_effluent"] = value
                        action["association_status"] = "observed"
                        break
                items.append(action)
        return {"items": items, "total": total, "page": page, "page_size": page_size}

    def get_cycle(self, cycle_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT data_json FROM cycles WHERE cycle_id=?", (cycle_id,)).fetchone()
        return self._loads(row["data_json"]) if row else None

    def list_cycles(self, limit: int) -> list[dict[str, Any]]:
        with self._lock, self._connect() as conn:
            rows = conn.execute("SELECT data_json FROM cycles ORDER BY sample_time DESC LIMIT ?", (limit,)).fetchall()
        return [self._loads(row["data_json"]) for row in rows]

    def list_cycles_page(self, page: int, page_size: int) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM cycles").fetchone()[0])
            rows = conn.execute(
                "SELECT data_json FROM cycles ORDER BY sample_time DESC LIMIT ? OFFSET ?",
                (page_size, (page - 1) * page_size),
            ).fetchall()
        return {"items": [self._loads(row["data_json"]) for row in rows], "total": total, "page": page, "page_size": page_size}

    def list_predictions_page(self, page: int, page_size: int) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            total = int(conn.execute("SELECT COUNT(*) FROM predictions").fetchone()[0])
            rows = conn.execute(
                "SELECT p.data_json,c.data_json AS cycle_json FROM predictions p JOIN cycles c ON c.cycle_id=p.cycle_id "
                "ORDER BY p.sample_time DESC,p.rowid DESC LIMIT ? OFFSET ?",
                (page_size, (page - 1) * page_size),
            ).fetchall()
        items = []
        for row in rows:
            prediction, cycle = self._loads(row["data_json"]), self._loads(row["cycle_json"])
            items.append({
                "cycle_id": cycle.get("cycle_id"), "sample_time": cycle.get("sample_time"),
                "target_time": cycle.get("target_time"), "image_time": cycle.get("image_time"),
                **prediction,
                "input_snapshot": prediction.get("input_snapshot") or cycle.get("water") or {},
                "recommendation": (cycle.get("recommendation") or {}).get("recommended_dosage_kg_per_kt"),
                "human_action": (cycle.get("human_action") or {}).get("actual_dosage_kg_per_kt"),
            })
        return {"items": items, "total": total, "page": page, "page_size": page_size}

    def _save_alarm(self, conn: sqlite3.Connection, alarm: dict[str, Any]) -> None:
        conn.execute(
            "INSERT INTO alarms(id,kind,severity,message,cycle_id,status,created_at,resolved_at,resolved_by,resolution_note,actual_dosage,data_json) "
            "VALUES(?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(id) DO UPDATE SET "
            "kind=excluded.kind,severity=excluded.severity,message=excluded.message,cycle_id=excluded.cycle_id,"
            "status=excluded.status,created_at=excluded.created_at,resolved_at=excluded.resolved_at,"
            "resolved_by=excluded.resolved_by,resolution_note=excluded.resolution_note,actual_dosage=excluded.actual_dosage,data_json=excluded.data_json",
            (alarm["id"], alarm.get("kind"), alarm.get("severity"), alarm.get("message"), alarm.get("cycle_id"),
             alarm.get("status") or "active", alarm.get("created_at"), alarm.get("resolved_at"),
             alarm.get("resolved_by"), alarm.get("resolution_note"), alarm.get("actual_dosage_kg_per_kt"), self._json(alarm)),
        )

    def save_alarm(self, alarm: dict[str, Any]) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            if alarm.get("status") == "resolved":
                latest = conn.execute("SELECT data_json FROM alarms WHERE id=?", (alarm["id"],)).fetchone()
                if latest:
                    current = self._loads(latest[0])
                    if current.get("status") == "resolved":
                        alarm.clear()
                        alarm.update(current)
                        return
                    for key in ("condition_status", "condition_updated_at", "latest_value", "latest_cycle_id", "consecutive_count", "message"):
                        if key in current:
                            alarm[key] = current[key]
            self._save_alarm(conn, alarm)

    def get_alarm(self, alarm_id: str) -> dict[str, Any] | None:
        with self._lock, self._connect() as conn:
            row = conn.execute("SELECT data_json FROM alarms WHERE id=?", (alarm_id,)).fetchone()
        return self._loads(row["data_json"]) if row else None

    def find_active_alarm(self, kind: str, cycle_id: str | None = None) -> dict[str, Any] | None:
        sql = "SELECT data_json FROM alarms WHERE status='active' AND kind=?"
        params: list[Any] = [kind]
        if cycle_id is not None:
            sql += " AND cycle_id=?"
            params.append(cycle_id)
        sql += " ORDER BY created_at DESC LIMIT 1"
        with self._lock, self._connect() as conn:
            row = conn.execute(sql, params).fetchone()
        return self._loads(row["data_json"]) if row else None

    def list_alarms(self, active_only: bool, limit: int) -> list[dict[str, Any]]:
        where = "WHERE status='active'" if active_only else ""
        with self._lock, self._connect() as conn:
            rows = conn.execute(f"SELECT data_json FROM alarms {where} ORDER BY created_at DESC LIMIT ?", (limit,)).fetchall()
        return [self._loads(row["data_json"]) for row in rows]

    def list_alarms_page(self, status: str, query: str, page: int, page_size: int) -> dict[str, Any]:
        term = f"%{query.strip()}%"
        search_sql = ""
        params: list[Any] = []
        if query.strip():
            search_sql = (
                " WHERE (message LIKE ? OR kind LIKE ? OR severity LIKE ? OR cycle_id LIKE ? "
                "OR resolved_by LIKE ? OR resolution_note LIKE ?)"
            )
            params.extend([term] * 6)
        with self._lock, self._connect() as conn:
            searched = f"SELECT * FROM alarms{search_sql}"
            count_rows = conn.execute(
                f"SELECT status,COUNT(*) AS count FROM ({searched}) GROUP BY status", params
            ).fetchall()
            counts = {"all": 0, "active": 0, "resolved": 0}
            for row in count_rows:
                counts[str(row["status"])] = int(row["count"])
                counts["all"] += int(row["count"])
            status_clause = "" if status == "all" else (" AND status=?" if search_sql else " WHERE status=?")
            list_params = [*params]
            if status != "all":
                list_params.append(status)
            total = counts["all"] if status == "all" else counts[status]
            rows = conn.execute(
                f"{searched}{status_clause} ORDER BY created_at DESC LIMIT ? OFFSET ?",
                [*list_params, page_size, (page - 1) * page_size],
            ).fetchall()
        return {
            "items": [self._loads(row["data_json"]) for row in rows], "total": total,
            "page": page, "page_size": page_size, "counts": counts,
            "query": query, "status": status, "active": counts["active"] > 0,
        }

    def record_event(self, event_type: str, event_time: str, cycle_id: str | None, source: str | None, payload: dict[str, Any]) -> None:
        dedupe_key = f"{event_type}|{event_time}|{source or ''}|{payload.get('filename') or ''}"
        with self._lock, self._connect() as conn:
            conn.execute(
                "INSERT INTO runtime_events(dedupe_key,event_type,event_time,cycle_id,source,payload_json,created_at) "
                "VALUES(?,?,?,?,?,?,?) ON CONFLICT(dedupe_key) DO UPDATE SET payload_json=excluded.payload_json,cycle_id=excluded.cycle_id",
                (dedupe_key, event_type, event_time, cycle_id, source, self._json(payload), datetime.now(timezone.utc).isoformat()),
            )

    def stats(self) -> dict[str, Any]:
        with self._lock, self._connect() as conn:
            counts = {
                table: int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in ("cycles", "predictions", "alarms", "runtime_events")
            }
            journal = str(conn.execute("PRAGMA journal_mode").fetchone()[0])
        file_sizes = {
            "database": self.db_path.stat().st_size if self.db_path.exists() else 0,
            "wal": Path(f"{self.db_path}-wal").stat().st_size if Path(f"{self.db_path}-wal").exists() else 0,
            "shared_memory": Path(f"{self.db_path}-shm").stat().st_size
            if Path(f"{self.db_path}-shm").exists()
            else 0,
        }
        return {
            "database": str(self.db_path), "journal_mode": journal,
            "size_bytes": sum(file_sizes.values()),
            "file_sizes": file_sizes,
            "counts": counts,
            "legacy_json_retained": all((self.root / name).exists() for name in ("cycles.json", "alarms.json")),
        }

    def backup(self) -> dict[str, Any]:
        backup_dir = self.root / "backups"
        backup_dir.mkdir(parents=True, exist_ok=True)
        target = backup_dir / f"runtime-{datetime.now(timezone.utc):%Y%m%d-%H%M%S-%f}.db"
        with self._lock, self._connect() as source, sqlite3.connect(target) as destination:
            source.backup(destination)
        return {"path": str(target), "size_bytes": target.stat().st_size, "created_at": datetime.now(timezone.utc).isoformat()}
