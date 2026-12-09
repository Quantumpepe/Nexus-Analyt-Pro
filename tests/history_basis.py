import os,time,re,sqlite3,ast,json,threading,tempfile
DB_WRITE_LOCK=threading.RLock()
from pathlib import Path
src=Path(__file__).resolve().parents[1].joinpath("app.py").read_text(encoding="utf-8-sig")
for fn in ast.parse(src).body:
    if isinstance(fn,ast.FunctionDef) and fn.name in ("_history_swap_basis","_history_check_exit","_nkr_session_trade_events","_history_saved_results","_engine_history_init"):
        exec(compile(ast.Module(body=[fn],type_ignores=[]),"app.py","exec"))
vault,stable,asset=["0x"+c*40 for c in "abc"]
tx="0x"+"1"*64
creation="0x"+"2"*64
_NKR_TRADE_EXECUTED_TOPIC="0x"+"4"*64
def log(i,buy,x,y):
    a,b=(stable,asset) if buy else (asset,stable)
    return dict(address=vault,blockNumber="0x20",logIndex=hex(i),transactionHash=creation if buy else tx,
        topics=[_NKR_TRADE_EXECUTED_TOPIC,"0x1","0x0",a],data="0x"+b[2:].zfill(64)+format(x,"064x")+format(y,"064x"))
logs=[log(1,True,10000000,5),log(2,True,20000000,5),log(3,False,4,15000000)]
def calc(ls):
    return _history_swap_basis(ls,vault,1,tx,stable,asset,6)
assert calc(logs)["difference"]=="3"
assert calc(logs[::-1])["costBasis"]=="12"
assert calc([logs[0],log(2,False,5,8000000)])["difference"]=="-2"
assert calc([logs[0],log(2,False,5,10000000)])["difference"]=="0"
assert calc(logs[2:]) is None
assert calc(logs+[logs[2]]) is None
assert calc([*logs[:2],dict(logs[2],removed=True)]) is None
assert calc([*logs[:2],dict(logs[2],address=asset)]) is None
class DB(sqlite3.Connection):
    def close(self): pass
tmp=tempfile.TemporaryDirectory()
path=tmp.name+"/history.sqlite"
db=sqlite3.connect(path,factory=DB)
db.executescript("""CREATE TABLE nexus_live_core_vault_sessions(wallet_address,engine,chain_id,vault_address,onchain_session_id,tx_hash,status,updated_ts);
CREATE TABLE nexus_live_operations(wallet_address,chain_id,vault_address,onchain_session_id,tx_hash,op_type,status);""")
db.execute("INSERT INTO nexus_live_core_vault_sessions VALUES(?,?,?,?,?,?,?,?)",("w","NKR",137,vault,"1",creation,"ACTIVE",1))
db.execute("INSERT INTO nexus_live_operations VALUES(?,?,?,?,?,?,?)",("w",137,vault,"1",tx,"EXIT","CONFIRMED"))
_db=lambda:db
_norm_addr=lambda x:x
_looks_like_evm_addr=lambda x:len(x)==42
_USDC_BY_CHAIN={137:stable}
_USDT_BY_CHAIN={}
_nexus_wallet_swap_decimals=lambda *args:6
def _rpc_call(cid,method,args):
    if method=="eth_blockNumber":return "0x20"
    if method=="eth_getTransactionReceipt":return dict(transactionHash=creation,status="0x1",blockNumber="0x1")
    return logs if args[0]["fromBlock"]=="0x1" else []
item=dict(blockNumber=32,tradeExecutedRaw=[dict(vault=vault,sessionId="1",tokenIn=asset,tokenOut=stable,amountInRaw="4",amountOutRaw="15000000")])
assert _history_check_exit("w","NKR",137,tx,item)["currency"]=="USDC"
assert _history_check_exit("other","NKR",137,tx,item) is None
assert _history_check_exit("w","TRADER",137,tx,item) is None
assert _history_check_exit("w","NKR",137,tx,dict(item,blockNumber=2001)) is None
changes=db.total_changes
assert _nkr_session_trade_events(137,vault,1)==[]
assert db.total_changes==changes
assert db.execute("SELECT status FROM nexus_live_core_vault_sessions").fetchone()[0]=="ACTIVE"
_engine_history_init()
block="0x"+"9"*64
item.update(receiptBlockHash=block,blockNumber=4001)
logs[-1].update(blockNumber=hex(4001),blockHash=block)
ranges=[]
def _rpc_call(cid,method,args):
    if method=="eth_getTransactionReceipt": return dict(transactionHash=creation,status="0x1",blockNumber="0x1")
    lo,hi=[int(args[0][k],16) for k in ("fromBlock","toBlock")]
    ranges.append((lo,hi))
    return [l for l in logs if lo<=int(l["blockNumber"],16)<=hi]
result=_history_check_exit("w","NKR",137,tx,item)
assert result["difference"]=="3" and ranges==[(1,2000),(2001,4000),(4001,4001)]
assert _history_check_exit("w","NKR",137,tx,dict(item,receiptBlockHash="wrong")) is None
assert _history_check_exit("w","NKR",137,tx,dict(item,blockNumber=16001)) is None
assert _history_check_exit("w","NKR",137,tx,item,0) is None
key=(137,tx)
_history_saved_results("w","NKR",{key:result})
sqlite3.Connection.close(db)
db=sqlite3.connect(path,factory=DB)
assert _history_saved_results("w","NKR")[key]==result
assert not _history_saved_results("other","NKR")
assert not _history_saved_results("w","GRID")
db.execute("UPDATE nexus_live_operations SET status='FAILED'")
assert not _history_saved_results("w","NKR")
db.execute("UPDATE nexus_live_operations SET status='CONFIRMED'")
_history_saved_results("w","NKR",{key:None})
assert not _history_saved_results("w","NKR")
sqlite3.Connection.close(db)
tmp.cleanup()
print("24 checks passed")