import sqlite3,json,re,threading
from pathlib import Path
from types import SimpleNamespace
src=Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
exec("def api_nexus_engine_history_sync():"+src.split("def api_nexus_engine_history_sync():")[1].split("# ENGINE-346")[0])
class DB(sqlite3.Connection):
    def close(self): pass
db=sqlite3.connect(":memory:",factory=DB)
db.execute("CREATE TABLE nexus_engine_event_history(wallet_address,engine,event_key,event_type,event_ts,payload_json,created_ts,updated_ts,UNIQUE(wallet_address,engine,event_key))")
_db=lambda:db
_nexus_wallet_from_request=lambda:("wallet",None)
_norm_addr=lambda x:x
_engine_history_normalize_engine=lambda x:x
_nexus_history_epoch_seconds=lambda x,y:x or y
now_ts=lambda:123
_engine_history_init=lambda:None
DB_WRITE_LOCK=threading.Lock()
jsonify=lambda x:x
body={}
request=SimpleNamespace(get_json=lambda **kwargs:body)
for eng in ["NKR","GRID","TRADER"]:
    def row(tx):
        return dict(eventKey="slot:1:EXIT",chain="ETH",tx_hash="0x"+tx*64,receiptStatus="CONFIRMED",metricsVerified=True)
    body.update(engine=eng,events=[row("a"),row("b"),row("b"),dict(eventKey="fake")])
    assert api_nexus_engine_history_sync()["written"]==3
    rows=[json.loads(x[0]) for x in db.execute("SELECT payload_json FROM nexus_engine_event_history WHERE engine=?",(eng,))]
    assert len(rows)==2 and len({x["txHash"] for x in rows})==2
    assert all(not x["onchainConfirmed"] and "receiptStatus" not in x and "metricsVerified" not in x for x in rows)
    db.execute("UPDATE nexus_engine_event_history SET payload_json=? WHERE engine=? AND event_key=?",('{"source":"WORKER"}',eng,"slot:1:EXIT"))
    body["events"]=[row("c")]
    api_nexus_engine_history_sync()
    assert db.execute("SELECT payload_json FROM nexus_engine_event_history WHERE engine=? AND event_key=?",(eng,"slot:1:EXIT")).fetchone()[0]=='{"source":"WORKER"}'
print("History SQLite checks passed")