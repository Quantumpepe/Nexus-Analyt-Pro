"""Gunicorn post-fork startup for the Nexus NKR/Trader worker.

No app import in the master process, no Flask request and no direct trade calls.
Enable explicitly only after lifecycle and recovery integration tests.
Grid restore also runs in the opted-in supervisor. LP refill is unchanged.
"""
import importlib
import os
import threading

def _autonomous_enabled():
    return os.getenv("NEXUS_AUTONOMOUS_WORKERS", "0").strip().lower() in {
        "1", "true", "yes", "on"
    }

def _supervise_nkr_trader(stop, log, ensure, interval=5.0):
    while not stop.is_set():
        try:
            ensure()
        except Exception as exc:
            log.warning("Nexus worker startup retry: %s", type(exc).__name__)
        if stop.wait(interval):
            break

def post_worker_init(worker):
    if not _autonomous_enabled():
        return
    previous = getattr(worker, "_nexus_worker_supervisor", None)
    if previous is not None and previous.is_alive():
        return
    nexus = importlib.import_module("app")
    stop = threading.Event()
    def ensure_workers():
        # Restore Grid independently of the NKR/Trader startup result.
        for name in ("_ensure_nkr_live_worker_started", "_restore_persisted_grid_autoruns"):
            try:
                getattr(nexus, name)()
            except Exception as exc:
                worker.log.warning("Nexus %s retry: %s", name, type(exc).__name__)
    supervisor = threading.Thread(
        target=_supervise_nkr_trader,
        args=(stop, worker.log, ensure_workers),
        name="nexus-nkr-trader-supervisor",
        daemon=True,
    )
    worker._nexus_worker_stop = stop
    worker._nexus_worker_supervisor = supervisor
    supervisor.start()

def worker_exit(server, worker):
    stop = getattr(worker, "_nexus_worker_stop", None)
    if stop is not None:
        stop.set()
