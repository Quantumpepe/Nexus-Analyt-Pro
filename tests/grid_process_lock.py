import os,sys,json,time,subprocess,tempfile,ast,threading
from pathlib import Path
src=Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
code=src[src.index("def _process_lock("):src.index("def _trim_grid_session(")]
exec(code)
with tempfile.TemporaryDirectory() as d:
    GRID_STATE_PATH=os.path.join(d,"grid.json")
    path=Path(GRID_STATE_PATH)
    lock=os.path.join(d,"worker.lock")
    child="import os,sys,json,threading\n"+code+"\n"
    def run(body):
        return subprocess.run([sys.executable,"-c",child+body,lock,GRID_STATE_PATH],capture_output=True,text=True,check=True).stdout.strip()
    with _process_lock(lock):
        assert run("print(_process_lock(sys.argv[1]) is None)")=="True"
    assert run("print(_process_lock(sys.argv[1]) is not None)")=="True"
    assert _process_lock(lock) is not None
    def state(**sessions):
        return {"GRID_SESSIONS":sessions,"GRID_CONFIGS":{}}
    assert not _grid_state_load()
    assert _grid_state_save(state(A=1))
    assert run("GRID_STATE_PATH=sys.argv[2]; s=_grid_state_load(); s['GRID_SESSIONS']['B']=2; print(_grid_state_save(s))")=="True"
    assert _grid_state_save(state(A=3))
    assert json.loads(path.read_text())==state(A=3,B=2)
    assert run("GRID_STATE_PATH=sys.argv[2]; s=_grid_state_load(); s['GRID_SESSIONS']['A']=4; print(_grid_state_save(s))")=="True"
    assert not _grid_state_save(state(A=5,C=6))
    assert json.loads(path.read_text())==state(A=4,B=2,C=6)
    last=path.read_bytes()
    assert not _grid_state_save(state(A=float("nan")))
    assert last==path.read_bytes()
    assert _grid_state_load()==state(A=4,B=2,C=6)
    replace=os.replace
    def fail(*args):raise OSError("simulated")
    os.replace=fail
    try:assert not _grid_state_save(state(A=9))
    finally:os.replace=replace
    assert last==path.read_bytes() and not list(Path(d).glob("*.tmp"))
    assert _grid_state_save(state(),reset=True)
    assert json.loads(path.read_text())==state()
    path.write_text("{broken")
    assert not _grid_state_save(state(A=9))
    assert path.read_text()=="{broken"
    DB_PATH=os.path.join(d,"worker.db")
    exec(src[src.index("_NKR_WORKER_LEADER_PID = None"):src.index("def _nkr_live_leader_loop(")])
    elected=threading.Event()
    _nkr_live_leader_loop=lambda:elected.set()
    with _process_lock(DB_PATH+".nkr-trader.lock"):
        worker=threading.Thread(target=_nkr_live_worker_loop,daemon=True)
        worker.start()
        assert not elected.wait(0.3)
    assert elected.wait(4)
    worker.join(2)
    assert not worker.is_alive() and _NKR_WORKER_LEADER_PID is None
print("Grid and worker takeover checks passed")