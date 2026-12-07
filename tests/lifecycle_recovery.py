"""Offline regression tests; only AST-extracted functions and temporary SQLite.
Run: python tests/lifecycle_recovery.py. Never imports the Flask application.
"""
import ast
import json
import re
import sqlite3
import tempfile
import threading
import time
from pathlib import Path

source = Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
tree = ast.parse(source)
wanted = {"_live_op_update", "_lifecycle_receipt_matches"}
nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in wanted]
assert {n.name for n in nodes} == wanted
for n in nodes:
    n.decorator_list = []
exec(compile(ast.Module(body=nodes, type_ignores=[]), "app.py", "exec"))
DB_WRITE_LOCK = threading.RLock()
_LIVE_OP_TERMINAL_STATES = ("SUCCEEDED", "FAILED", "ABORTED")
_live_ops_init = lambda: None

def _db():
    return sqlite3.connect(DB_PATH, timeout=5)

def claim(oid, attempt=1):
    return _live_op_update(oid, "RECOVERING", request_body_hash="body",
        privy_idempotency_key="lifecycle-key", expected_attempt=attempt,
        expected_status="RESERVED", lifecycle_claim=True)

with tempfile.TemporaryDirectory() as tmp:
    DB_PATH = str(Path(tmp) / "isolated.sqlite")
    db = _db()
    db.execute("""CREATE TABLE nexus_live_operations(
        operation_id TEXT PRIMARY KEY, op_type TEXT, wallet_address TEXT,
        chain_id INTEGER, vault_address TEXT, onchain_session_id TEXT,
        status TEXT, attempt INTEGER, expires_ts INTEGER, updated_ts INTEGER,
        completed_ts INTEGER, tx_hash TEXT DEFAULT '', error_text TEXT DEFAULT '',
        request_body_hash TEXT DEFAULT '', privy_idempotency_key TEXT DEFAULT '',
        meta_json TEXT DEFAULT '{}')""")
    def insert(oid, op, status="RESERVED", chain=1, wallet="w", vault="v", session="1", expires=None):
        db.execute("""INSERT INTO nexus_live_operations(operation_id, op_type,
            wallet_address,chain_id,vault_address,onchain_session_id,status,
            attempt,expires_ts,updated_ts) VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (oid,op,wallet,chain,vault,session,status,1,
             int(time.time())+300 if expires is None else expires,0))
        db.commit()

    insert("trade", "ENTRY", "RECOVERING")
    insert("stop", "START_CLOSING")
    assert not claim("stop")
    assert db.execute("SELECT status FROM nexus_live_operations WHERE operation_id='stop'").fetchone()[0] == "RESERVED"
    insert("bnb", "START_CLOSING", chain=56)
    insert("pol", "FINALIZE", chain=137)
    insert("other-wallet", "FINALIZE", wallet="other")
    insert("other-vault", "FINALIZE", vault="other")
    insert("other-session", "FINALIZE", session="2")
    for oid in ("bnb", "pol", "other-wallet", "other-vault", "other-session"):
        assert claim(oid), oid
    insert("expired", "FINALIZE", chain=56, session="expired", expires=0)
    assert not claim("expired")
    insert("attempt", "START_CLOSING", chain=137, session="attempt")
    assert not claim("attempt", attempt=2)
    assert claim("attempt")
    assert not claim("attempt")
    assert not _live_op_update("attempt", "FAILED", expected_attempt=2, expected_status="RECOVERING")
    assert _live_op_update("attempt", "SUCCEEDED", expected_attempt=1, expected_status="RECOVERING")
    assert not _live_op_update("attempt", "FAILED", expected_attempt=1, expected_status="RECOVERING")
    insert("a", "START_CLOSING", session="race")
    insert("b", "FINALIZE", session="race")
    barrier = threading.Barrier(2)
    result = []
    def run(oid):
        barrier.wait()
        result.append(claim(oid))
    threads = [threading.Thread(target=run, args=(oid,)) for oid in ("a","b")]
    for t in threads: t.start()
    for t in threads: t.join(10)
    assert sorted(result) == [False, True]
    db.close()

tx = "0x" + "a"*64
good = {"transactionHash": tx, "status": "0x1"}
assert _lifecycle_receipt_matches(good, tx, 1)
assert not _lifecycle_receipt_matches(good, tx, 0)
assert _lifecycle_receipt_matches({**good, "status": "0x0"}, tx, 0)
for bad in (None, {}, {"transactionHash": tx}, {**good, "status": "invalid"},
            {**good, "transactionHash": "0x"+"b"*64}, {**good, "status": "0x2"}):
    assert not _lifecycle_receipt_matches(bad, tx, 0)
    assert not _lifecycle_receipt_matches(bad, tx, 1)
assert not _lifecycle_receipt_matches({"transactionHash":"0x", "status":"0x1"}, "0x", 1)
print("Lifecycle recovery offline checks passed")
