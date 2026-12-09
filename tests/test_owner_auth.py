import ast, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock

class OwnerTests(unittest.TestCase):
    def setUp(self):
        src = Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
        tree = ast.parse(src)
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_require_owner_system_info")
        self.owner = "0x" + "a"*40
        self.other = "0x" + "b"*40
        self.query = {}
        self.headers = {}
        self.verify = Mock(return_value=self.owner)
        env = dict(_owner_system_info_wallet=lambda:self.owner, _capital_route_verified_wallet=self.verify,
                   _looks_like_evm_addr=lambda x:len(x)==42, _norm_addr=lambda x:x.lower(),
                   jsonify=lambda x:x, now_ts=lambda:0,
                   request=NS(headers=self.headers,args=NS(getlist=lambda k:self.query.get(k, []))))
        exec(compile(ast.Module(body=[fn],type_ignores=[]),"app.py","exec"),env)
        self.guard = env["_require_owner_system_info"]

    def test_owner(self):
        self.assertEqual(self.guard(), (self.owner, None))
    def test_spoofed_header(self):
        self.headers["X-Wallet-Address"] = self.owner
        self.verify.return_value = ""
        self.assertEqual(self.guard()[1][1],401)
    def test_other_account(self):
        self.verify.return_value = self.other
        self.query["wallet"] = [self.owner]
        self.assertEqual(self.guard()[1][1],403)
    def test_duplicate(self):
        self.query["wallet"] = [self.owner,self.other]
        self.assertEqual(self.guard()[1][1],403)
    def test_alias(self):
        self.query["wallet_address"] = [self.other]
        self.assertEqual(self.guard()[1][1],403)
    def test_header_conflict(self):
        self.headers["X-Wallet-Address"] = self.other
        self.assertEqual(self.guard()[1][1],403)
    def test_unavailable(self):
        self.verify.side_effect = RuntimeError()
        self.assertEqual(self.guard()[1][1],401)

if __name__ == "__main__":
    unittest.main()
