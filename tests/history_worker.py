import sqlite3,json,threading,re,time,math
from types import SimpleNamespace
from pathlib import Path
src=Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
exec(src[src.index("def _engine_history_init():"):src.index('@app.route("/api/nexus/engine-history",')]+src[src.index("def api_nexus_engine_history_get():"):src.index('@app.route("/api/nexus/engine-history/sync",')])
class DB(sqlite3.Connection):
    def close(self): pass
db=sqlite3.connect(":memory:",factory=DB)
db.row_factory=sqlite3.Row
db.executescript("""CREATE TABLE nexus_live_operations(operation_id,op_type,status,tx_hash,updated_ts,chain_id,onchain_session_id,token_address,wallet_address,vault_address);
CREATE TABLE nexus_live_core_vault_sessions(wallet_address,chain_id,vault_address,onchain_session_id,engine);
INSERT INTO nexus_live_core_vault_sessions VALUES ('w',137,'v',1,'GRID');
INSERT INTO nexus_live_operations VALUES ('id','EXIT','FAILED','',1700000000,137,1,'','w','v');""")
_db=lambda:db
_nexus_wallet_from_request=lambda:("w",None)
_norm_addr=lambda x:x
_nexus_history_epoch_seconds=lambda x,y=0:x or y
now_ts=lambda:123
DB_WRITE_LOCK=threading.RLock()
jsonify=lambda x:x
for eng in ("GRID","TRADER","NKR"):
    request=SimpleNamespace(args={"engine":eng})
    for _ in range(2):
        assert _history_worker_issue("w",eng,"POL",1,"POL","SELL","quoter_failed SECRET",2)
    assert _engine_history_record("w",eng,"EXIT",estimatedNetUsd=-1,estimatedGrossUsd=0,txHash="0x"+"a"*64)
    events=api_nexus_engine_history_get()["events"]
    assert len(events)==(3 if eng=="GRID" else 2),events
    assert "SECRET" not in str(events)
    assert any(e["reason"]=="QUOTE_ERROR" for e in events)
    assert any(e.get("estimatedNetUsd")==-1 and e["netUsd"] is None and e["estimatedGrossUsd"]==0 for e in events)
print("SQLite OK")