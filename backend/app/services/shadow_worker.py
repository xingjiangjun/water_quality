"""One low-concurrency inference process, independent of API request handling."""
import fcntl
import logging
import os
import time


def run(stop, root=None):
    # Set before importing numpy/model libraries in this spawned process.
    for name in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS", "MKL_NUM_THREADS", "NUMEXPR_NUM_THREADS"):
        os.environ[name] = "1"
    from app.services import shadow_service as shadow
    if root is not None:
        from pathlib import Path
        shadow.runtime_service._ROOT = Path(root)
    db = shadow.store()
    lock_path = db.root / "shadow-worker.lock"
    with lock_path.open("a") as lock:
        monitored_at = 0
        while not stop.is_set():
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                stop.wait(5)
        if stop.is_set():
            return
        with db._connect() as conn:
            conn.execute("UPDATE shadow_jobs SET lease_until=? WHERE state='running'", (time.time(),))
        while not stop.is_set():
            try:
                with db._connect() as conn:
                    db._set_metadata(conn, "shadow_worker", {"pid": os.getpid(), "heartbeat": shadow.now_iso(), "status": "running"})
                worked = shadow.process_one()
                if time.time() - monitored_at >= 30:
                    shadow.monitor_sources()
                    monitored_at = time.time()
                if not worked:
                    stop.wait(1)
            except Exception:
                logging.exception("Shadow worker iteration failed; intake remains available")
                stop.wait(2)
        with db._connect() as conn:
            db._set_metadata(conn, "shadow_worker", {"pid": os.getpid(), "heartbeat": shadow.now_iso(), "status": "stopped"})


def start():
    import multiprocessing
    ctx = multiprocessing.get_context("spawn")
    stop = ctx.Event()
    from app.services import runtime_service
    process = ctx.Process(target=run, args=(stop, str(runtime_service._ROOT)), name="shadow-inference", daemon=True)
    process.start()
    return process, stop


def stalled(pid, seconds=180):
    """A stuck model is killed as a whole process, never inside the API process."""
    import json
    from app.services import runtime_service
    from app.services.shadow_alarm import utc
    with runtime_service._store()._connect() as conn:
        row = conn.execute("SELECT value_json FROM metadata WHERE key='shadow_worker'").fetchone()
    if not row:
        return False
    state = json.loads(row[0])
    return state.get("pid") == pid and time.time()-utc(state["heartbeat"]).timestamp() > seconds
