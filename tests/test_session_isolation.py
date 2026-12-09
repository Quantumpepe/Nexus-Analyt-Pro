import ast, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from typing import Optional

NAMES = ["_session_identity", "_nexus_wallet_from_request", "_get_owned_session", "api_grid_stop_all", "api_grid_history_clear", "api_grid_reset_all", "api_grid_summary", "api_grid_config"]
SRC = Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
TREE = ast.parse(SRC)
FUNCS = [n for n in TREE.body if isinstance(n, ast.FunctionDef) and n.name in NAMES]
for node in FUNCS:
    node.decorator_list = []
CODE = compile(ast.Module(body=FUNCS, type_ignores=[]), "app.py", "exec")

class SessionIsolation(unittest.TestCase):
    def setUp(self):
        self.a, self.b = "0x"+"a"*40, "0x"+"b"*40
        self.body, self.query = {}, {}
        self.user = self.a
        self.sessions = {key:dict(wallet_address=owner, orders=[dict(status="OPEN"),dict(status="FILLED")], fills=[1])
                         for key,owner in [("A",self.a),("B",self.b),("L","")]}
        self.env = dict(Optional=Optional, GRID_SESSIONS=self.sessions, GRID_CONFIGS={"A":1,"B":2},
            request=NS(args=NS(getlist=lambda k:self.query.get(k,[]),get=lambda k:self.query.get(k,[None])[0]),
                       get_json=lambda **kw:self.body),
            _grid_verified_user_wallet=lambda:self.user, _norm_addr=lambda x:x.lower(),
            _grid_item_variants=lambda x:[x], _ensure_pnl=lambda s:None,
            _trim_grid_session=lambda s:s, _persist_grid_state=lambda:None,
            jsonify=lambda x:x, now_ts=lambda:1, err=lambda msg,status:(msg,status),
            _require_owner_system_info=lambda:(None,("denied",403)))
        exec(CODE,self.env)

    def test_anonymous(self):
        self.user=""
        self.body["wallet"]=self.a
        self.assertEqual(self.env["_nexus_wallet_from_request"]()[1][1],401)
    def test_mixed_query(self):
        self.query["wallet"]=[self.a,self.b]
        self.assertFalse(self.env["_session_identity"]())
    def test_mixed_body(self):
        self.body["walletAddress"]=self.b
        self.assertFalse(self.env["_session_identity"]())
    def test_matches(self):
        self.body["wallet_address"]=self.a.upper()
        self.assertEqual(self.env["_session_identity"](),self.a)
    def test_unowned(self):
        self.assertIsNone(self.env["_get_owned_session"]("L",self.a))
    def test_foreign(self):
        self.assertIsNone(self.env["_get_owned_session"]("B",self.a))
    def test_stop(self):
        self.env["api_grid_stop_all"]()
        self.assertTrue(self.sessions["A"]["stopped"])
        for k in ["B","L"]:
            self.assertEqual(self.sessions[k]["orders"][0]["status"],"OPEN")
            self.assertNotIn("stopped",self.sessions[k])
    def test_clear(self):
        self.body["all"]=True
        self.env["api_grid_history_clear"]()
        self.assertEqual(self.sessions["A"]["fills"],[])
        for k in ["B","L"]:
            self.assertEqual(self.sessions[k]["fills"],[1])
    def test_summary(self):
        self.assertEqual([x["item"] for x in self.env["api_grid_summary"]()["items"]],["A"])
    def test_config(self):
        self.query["item"]=["B"]
        self.assertEqual(self.env["api_grid_config"]()[1],404)
    def test_reset_denied(self):
        self.assertEqual(self.env["api_grid_reset_all"]()[1],403)
        self.assertEqual(len(self.sessions),3)

if __name__ == "__main__":
    unittest.main()
