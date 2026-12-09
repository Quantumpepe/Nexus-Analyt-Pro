"""Offline Grid worker regression checks. No Flask import, RPC or real trades.
Run: python tests/grid_worker_snapshot.py (Linux).
"""
import ast
import json
import multiprocessing as mp
import os
import tempfile
import time
from pathlib import Path

src = Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
names = {"_process_lock", "_grid_read_snapshot", "_grid_autorun_worker_key",
         "_grid_autorun_snapshot_allows", "_grid_autorun_guard_path"}
nodes = [n for n in ast.parse(src).body if isinstance(n, ast.FunctionDef) and n.name in names]
assert {n.name for n in nodes} == names
exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"))

_CHAIN_ID_BY_KEY = {"ETH": 1, "BNB": 56, "POL": 137}
def _normalize_chain_key(s):
    return {"ETHEREUM":"ETH","BSC":"BNB","POLYGON":"POL","MATIC":"POL"}.get(str(s).upper(), str(s).upper())
def _grid_chain_key(s):
    return s if s in _CHAIN_ID_BY_KEY else ""
def _norm_addr(s):
    return str(s).lower()

def attempt_lock(path, queue):
    lock = _process_lock(path)
    queue.put(lock is not None)
    if lock:
        lock.close()

def hold_lock(path, ready):
    with _process_lock(path):
        ready.set()
        time.sleep(20)

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as d:
        GRID_STATE_PATH = str(Path(d) / "grid.json")
        w = "0x" + "a" * 40
        s = {"chain":"POL","wallet_address":w,"running":True,"autorun":True,"stopped":False}
        def save(sessions):
            Path(GRID_STATE_PATH).write_text(json.dumps({"GRID_SESSIONS":sessions,"GRID_CONFIGS":{}}))
        assert not _grid_autorun_snapshot_allows("POL", s)
        save({"POL":s})
        assert _grid_autorun_snapshot_allows("POL:POL", s)
        assert _grid_autorun_worker_key("POL", s) == _grid_autorun_worker_key("POL:POL", s)
        save({"POL":{**s,"stopped":True}})
        assert not _grid_autorun_snapshot_allows("POL", s)
        save({"POL":{**s,"autorun":False}})
        assert not _grid_autorun_snapshot_allows("POL", s)
        save({"POL":{**s,"running":False}})
        assert not _grid_autorun_snapshot_allows("POL", s)
        save({"POL":s,"POL:POL":{**s,"stopped":True}})
        assert not _grid_autorun_snapshot_allows("POL", s)
        save({"POL":{**s,"wallet_address":"0x"+"b"*40}})
        assert not _grid_autorun_snapshot_allows("POL", s)
        save({"ETH":{**s,"chain":"ETH"}})
        assert not _grid_autorun_snapshot_allows("POL", s)
        Path(GRID_STATE_PATH).write_text("invalid")
        assert not _grid_autorun_snapshot_allows("POL", s)

        path = _grid_autorun_guard_path("POL:POL")
        ctx = mp.get_context("fork")
        ready = ctx.Event()
        p = ctx.Process(target=hold_lock, args=(path,ready))
        p.start()
        try:
            assert ready.wait(3)
            q = ctx.Queue()
            p2 = ctx.Process(target=attempt_lock, args=(path,q))
            p2.start()
            p2.join(3)
            assert q.get(timeout=2) is False
        finally:
            p.terminate()
            p.join(3)
        q = ctx.Queue()
        p2 = ctx.Process(target=attempt_lock,args=(path,q))
        p2.start()
        p2.join(3)
        assert q.get(timeout=2) is True
    print("12 Grid worker snapshot and OS lock checks passed")
