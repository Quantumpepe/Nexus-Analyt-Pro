"""Offline Grid lock, Stop-All and restart regression tests (Linux, no RPC)."""
import ast
import json
import os
import sqlite3
import tempfile
import threading
import time
import multiprocessing as mp
from contextlib import contextmanager
from functools import wraps
from pathlib import Path


def load(source):
    names = {"_GridStateUnavailable", "_GridExecutionBusy", "_process_lock",
             "_grid_read_snapshot", "_grid_execution_guard", "_grid_serialized_route",
             "_restore_persisted_grid_autoruns", "_grid_autorun_worker_key",
             "_grid_autorun_snapshot_allows", "api_grid_stop_all"}
    nodes = [n for n in ast.parse(source).body
             if isinstance(n, (ast.ClassDef, ast.FunctionDef)) and n.name in names]
    assert {n.name for n in nodes} == names
    for node in nodes:
        if node.name == "api_grid_stop_all":
            node.decorator_list = []
    ns = dict(os=os, json=json, time=time, _grid_contextmanager=contextmanager,
              _grid_wraps=wraps, _GRID_EXEC_LOCK=threading.RLock(),
              _GRID_EXEC_DEPTH=threading.local(), _GRID_LOCAL_BASE={}, _GRID_DISK_BASE={},
              GRID_SESSIONS={}, GRID_CONFIGS={}, _GRID_AUTORUN_RESTORE_LOCK=threading.RLock(),
              _GRID_AUTORUN_RESTORE_LAST_TS=0, _GRID_AUTORUN_RESTORE_INTERVAL_SEC=0,
              _CHAIN_ID_BY_KEY={"ETH":1,"BNB":56,"POL":137},
              _normalize_chain_key=lambda s: str(s).upper(), _grid_chain_key=lambda s: s.split(":")[0],
              _session_identity=lambda: "a", _norm_addr=lambda s: s.lower(),
              _trim_grid_session=lambda s: s, err=lambda msg, code: (msg, code),
              now_ts=lambda: 123, jsonify=lambda d: d, DB_WRITE_LOCK=threading.Lock())
    exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"), ns)
    return ns


def hold(ns, ready, release):
    with ns["_grid_execution_guard"]():
        ready.set()
        release.wait(10)


def run(source):
    ns = load(source)
    with tempfile.TemporaryDirectory() as d:
        state = Path(d) / "grid.json"
        db = Path(d) / "grid.sqlite"
        ns["GRID_STATE_PATH"] = str(state)
        ns["_db"] = lambda: sqlite3.connect(db)
        active = dict(wallet_address="a", running=True, stopped=False, autorun=True)
        own = {chain: dict(active, chain=chain, wallet_locked_usd=10, wallet_available_usd=3,
                           orders=[dict(status="OPEN", side="BUY", usd_locked=10), dict(status="FILLED")])
               for chain in ("ETH", "BNB", "POL")}
        other = dict(active, wallet_address="b", chain="POL")
        def save(sessions):
            state.write_text(json.dumps({"GRID_SESSIONS":sessions,"GRID_CONFIGS":{}}))
        save({**own, "POL:OTHER":other})
        def persist():
            save(ns["GRID_SESSIONS"])
            return True
        ns["_persist_grid_state"] = persist
        with sqlite3.connect(db) as con:
            con.execute("CREATE TABLE grid_orders(wallet_address TEXT, chain TEXT, status TEXT, cancelled_ts INTEGER, updated_ts INTEGER)")
            con.executemany("INSERT INTO grid_orders VALUES(?,?,?,NULL,NULL)",
                            [("a", c, "OPEN") for c in own] + [("a","ETH","OPEN"),("a","BNB","FILLED"),("a","POL","PAUSED"),("b","POL","OPEN")])
        stop = ns["_grid_serialized_route"](ns["api_grid_stop_all"])
        # A failed persistence must not cancel SQLite orders.
        ns["_persist_grid_state"] = lambda: False
        assert stop() == ("grid_stop_all_persistence_conflict", 409)
        with sqlite3.connect(db) as con:
            assert con.execute("SELECT count(*) FROM grid_orders WHERE status='OPEN'").fetchone()[0] == 5
        ns["_persist_grid_state"] = persist
        # SQLite failure leaves durable stop intent, and a retry completes cancellation.
        original_db = ns["_db"]
        def fail_db():
            raise OSError("unavailable")
        ns["_db"] = fail_db
        assert stop() == ("grid_stop_all_sqlite_failed_retry", 503)
        assert all(not s["running"] and s["stopped"] for s in json.loads(state.read_text())["GRID_SESSIONS"].values() if s["wallet_address"]=="a")
        ns["_db"] = original_db
        assert stop()["cancelled_orders"] == 4
        assert stop()["cancelled_orders"] == 0
        for chain in own:
            s = ns["GRID_SESSIONS"][chain]
            assert s["wallet_locked_usd"] == 0 and s["wallet_available_usd"] == 13
            assert [o["status"] for o in s["orders"]] == ["CANCELLED","FILLED"]
            assert not ns["_grid_autorun_snapshot_allows"](chain, s, False)
        with sqlite3.connect(db) as con:
            assert con.execute("SELECT status,count(*) FROM grid_orders GROUP BY status ORDER BY status").fetchall() == [("CANCELLED",4),("FILLED",1),("OPEN",1),("PAUSED",1)]
        ns["_session_identity"] = lambda: None
        assert stop() == ("verified_wallet_required",401)
        # Disk state, rather than stale RAM, decides which sessions restart.
        save({"ETH":dict(active,chain="ETH"), "BNB":dict(active,chain="BNB",stopped=True),
              "POL":dict(active,chain="POL",autorun=False), "POL:OLD":dict(wallet_address="a",chain="POL")})
        ns["GRID_SESSIONS"] = {"stale":active}
        started = []
        ns["_ensure_grid_autorun"] = lambda item, interval: started.append(item)
        ns["_restore_persisted_grid_autoruns"]()
        assert started == ["ETH"]
        assert ns["_grid_autorun_snapshot_allows"]("POL", dict(active,chain="POL"), False)
        assert not ns["_grid_autorun_snapshot_allows"]("POL", dict(active,chain="POL"))
        with ns["_grid_execution_guard"]():
            with ns["_grid_execution_guard"]():
                assert "ETH" in ns["GRID_SESSIONS"]
        # Two real OS processes contend for the same execution lock.
        ctx = mp.get_context("fork")
        ready, release = ctx.Event(), ctx.Event()
        proc = ctx.Process(target=hold, args=(ns,ready,release))
        proc.start()
        try:
            assert ready.wait(3)
            try:
                with ns["_grid_execution_guard"](wait=False):
                    raise AssertionError("concurrent guard entered")
            except ns["_GridExecutionBusy"]:
                pass
            started.clear()
            ns["_restore_persisted_grid_autoruns"]()
            assert not started
        finally:
            release.set()
            proc.join(3)
            if proc.is_alive():
                proc.terminate(); proc.join()
        assert proc.exitcode == 0
        with ns["_grid_execution_guard"](wait=False):
            assert "ETH" in ns["GRID_SESSIONS"]
        state.write_text("invalid")
        assert stop() == ("grid_shared_state_unavailable",503)
    print("Grid: SQLite isolation, retry, durable stop, restart selection, reentrancy, OS contention and invalid-state checks passed")


if __name__ == "__main__":
    run(Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig"))
