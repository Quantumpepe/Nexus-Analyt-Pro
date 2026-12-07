import os,threading,time,uuid,tempfile,sqlite3,ast
from types import SimpleNamespace
from pathlib import Path
src=Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
for fn in ast.parse(src).body:
    if isinstance(fn,ast.FunctionDef) and fn.name in ["_process_lock","_recovery_jobs_init","_recovery_job_get","api_nexus_live_reservation_recover"]:
        fn.decorator_list=[]
        exec(compile(ast.Module(body=[fn],type_ignores=[]),"app.py","exec"))
def _db():
    db=sqlite3.connect(DB_PATH)
    db.row_factory=sqlite3.Row
    return db
DB_WRITE_LOCK=threading.RLock()
_CORE_SYSTEM_ID={"TRADER":1}
_session_identity=lambda:"w"
_norm_addr=lambda x:x
_nkr_session_identity=lambda **kw:"x"
_privy_wallet_id_for_user=lambda w:"id"
jsonify=lambda x:x
err=lambda reason,status:(reason,status)
now_ts=lambda:123
body=dict(engine="TRADER",chainId=137,sessionId=1,execute=True)
request=SimpleNamespace(args={},method="GET",get_json=lambda **kw:body)
_discover_wallet_core_sessions=lambda *args:("vault",5,[dict(sessionId=i,statusId=3,openAssetCount=n) for i,n in enumerate([0,2,None],1)])
api=api_nexus_live_reservation_recover
preview=api()
assert [v["sessionId"] for v in preview["candidates"]]==[1]
assert preview["blockedOpenPositions"][0]["openAssetCount"]==2
assert len(preview["blockedOpenPositions"])==2
request.method="POST"
body["execute"]="false"
assert api()["mode"]=="preview"
body["execute"]=True
body["sessionId"]=2
assert api()[1]==409
body["sessionId"]=1
start=threading.Event()
finish=threading.Event()
calls=[]
def _run_recovery_job(*args):
    calls.append(args[0])
    start.set()
    finish.wait(4)
with tempfile.TemporaryDirectory() as d:
    DB_PATH=os.path.join(d,"test.db")
    assert api()[1]==202
    assert start.wait(2)
    assert api()[1]==409
    assert len(calls)==1
    finish.set()
    for thread in threading.enumerate():
        if thread.name.startswith("vault-recovery-"):thread.join(3)
    db=_db()
    db.execute("UPDATE nexus_core_vault_recovery_jobs SET job_status='RUNNING',receipt_status='submitting'")
    db.commit()
    db.close()
    assert api()[0]["error"]=="recovery_requires_receipt_review"
    assert len(calls)==1
print("Recovery checks passed")