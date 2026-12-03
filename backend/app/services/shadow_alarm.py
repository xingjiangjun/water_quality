"""Persistent, transaction-scoped alarm state; one vote per chronological cycle."""
from datetime import datetime, timedelta, timezone
import hashlib
import json


def utc(value):
    value = datetime.fromisoformat(str(value).replace("Z", "+00:00")) if not isinstance(value, datetime) else value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone(timedelta(hours=8)))
    return value.astimezone(timezone.utc)


def evaluate(store, conn, *, scope, cycle, prediction, config):
    """Caller owns transaction. Comparison models/backfills cannot affect alarms."""
    if not prediction.get("alarm_eligible", True):
        return None
    sample = utc(cycle["sample_time"]).replace(second=0, microsecond=0)
    key = "alarm_state_v2:" + scope
    row = conn.execute("SELECT value_json FROM metadata WHERE key=?", (key,)).fetchone()
    state = json.loads(row[0]) if row else {}
    if state.get("last_time") and sample <= utc(state["last_time"]):
        return None
    value = prediction.get("predicted_turbidity")
    valid = prediction.get("prediction_status", "ok") == "ok" and value is not None
    kind = ("turbidity_low" if value < config["alarm_low_turbidity"] else
            "turbidity_high" if value > config["alarm_high_turbidity"] else None) if valid else None
    rule = [config["alarm_low_turbidity"], config["alarm_high_turbidity"], config["alarm_consecutive_count"], config["prediction_interval_minutes"]]
    consecutive = (state.get("last_time") and
                   sample - utc(state["last_time"]) == timedelta(minutes=config["prediction_interval_minutes"]) and
                   state.get("kind") == kind and state.get("rule") == rule)
    count = state.get("count", 0) + 1 if consecutive else 1
    alarm = None
    old_id = state.get("alarm_id")
    continuing = bool(consecutive and kind)
    if old_id and not continuing:
        old = store.get_alarm(old_id)
        if old:
            old["condition_status"] = "recovered" if valid and kind is None else "interrupted"
            old["condition_updated_at"] = sample.isoformat()
            store._save_alarm(conn, old)
    alarm_id = old_id if continuing else None
    if kind and count >= config["alarm_consecutive_count"]:
        if alarm_id:
            alarm = store.get_alarm(alarm_id)
        if not alarm:
            alarm_id = "shadow-alarm-" + hashlib.sha256(f"{scope}|{sample.isoformat()}|{kind}".encode()).hexdigest()[:24]
            alarm = {"id": alarm_id, "kind": kind, "severity": "green" if kind.endswith("low") else "red",
                     "status": "active", "created_at": datetime.now(timezone.utc).isoformat(),
                     "cycle_id": cycle["cycle_id"], "scope": scope}
        # Acknowledgement does not reopen a continuing event or imply recovery.
        alarm.update(message=f"预测出水浊度 {value:.3f} NTU {'低于下限，可能可以降药' if kind.endswith('low') else '高于上限，请人工核查'}",
                     latest_value=value, latest_cycle_id=cycle["cycle_id"], consecutive_count=count,
                     condition_status="ongoing", condition_updated_at=sample.isoformat())
        store._save_alarm(conn, alarm)
    store._set_metadata(conn, key, {"last_time": sample.isoformat(), "kind": kind,
                                  "count": count if kind else 0, "alarm_id": alarm_id, "rule": rule})
    return alarm
