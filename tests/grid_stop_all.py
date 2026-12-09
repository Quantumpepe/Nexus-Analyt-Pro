import ast
from pathlib import Path

def run(source):
    node, = [n for n in ast.parse(source).body
             if isinstance(n, ast.FunctionDef) and n.name == "api_grid_stop_all"]
    node.decorator_list = []
    ns = dict(_session_identity=lambda: "a", err=lambda msg, code: (msg, code),
              now_ts=lambda: 123, _norm_addr=lambda s: s.lower(),
              _trim_grid_session=lambda s: s, jsonify=lambda d: d)
    exec(compile(ast.Module(body=[node], type_ignores=[]), "app.py", "exec"), ns)
    stop = ns["api_grid_stop_all"]
    for chain in ("ETH", "BNB", "POL"):
        own = dict(wallet_address="A", running=True, stopped=False,
                   wallet_locked_usd=10, wallet_available_usd=3,
                   orders=[dict(status="OPEN", side="BUY", usd_locked=10),
                           dict(status="FILLED"), dict(status="OPEN", side="SELL")])
        other = dict(wallet_address="b", running=True, orders=[dict(status="OPEN")])
        ns["GRID_SESSIONS"] = {chain: own, chain+":OTHER": other}
        ns["_persist_grid_state"] = lambda: True
        assert stop()["stopped_all"] is True
        assert own["stopped"] and not own["running"]
        assert [o["status"] for o in own["orders"]] == ["CANCELLED", "FILLED", "CANCELLED"]
        assert own["orders"][0]["cancelled_ts"] == 123
        assert own["wallet_locked_usd"] == 0 and own["wallet_available_usd"] == 13
        assert other["running"] and other["orders"][0]["status"] == "OPEN"
        assert stop()["stopped_all"] and own["wallet_available_usd"] == 13
    ns["_persist_grid_state"] = lambda: False
    assert stop() == ("grid_stop_all_persistence_conflict", 409)
    ns["_session_identity"] = lambda: None
    assert stop() == ("verified_wallet_required", 401)
    print("Stop-all: 3 chain scenarios, repeat, persistence failure, unauthorized passed")

if __name__ == "__main__":
    run(Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig"))
