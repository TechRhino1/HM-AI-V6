import sys,os; sys.path.insert(0,os.getcwd()); sys.path.insert(0,"D:/HM_V5.0/scratch/scalp13")
import numpy as np,pandas as pd
from tools.audit_trade_quality import load_symbol,replay
from jarvis.backtesting.trade_simulator import Geometry
df,c=load_symbol("XAUUSD","M5",365)
m=df.set_index("time").close.resample("ME").last(); print("gold start/end",df.close.iloc[0],df.close.iloc[-1]); print(m.round(0).to_dict())
import re; src=open("D:/HM_V5.0/scratch/scalp13/rep.py").read(); ns={"np":np,"pd":pd}; exec(src[src.index("def seq"):src.index("S=lambda")],ns)
def run(q,name):
    t=replay("XAUUSD",df,q.sort_values("bar_idx"),Geometry(tp_r=2.5),0.005,0.0,flatten_rollover=True); t["ts"]=df.time.to_numpy()[t.bar_idx]; t["ts"]=pd.to_datetime(t.ts,utc=True); t["day"]=t.ts.dt.date
    s=ns["seq"](t); print(f"{name:34}",ns["st"](s)); return s
sell,buy=c[c.side=="SELL"],c[c.side=="BUY"]
s=run(sell,"engine SELL"); run(buy,"engine BUY")
# control: the same stop size, opposite side, at the engine's BUY bars / SELL bars
def flip(q):
    q=q.copy(); cl=df.close.to_numpy()[q.bar_idx]; d=(q.fill-q.sl).abs(); sp=(q.fill-cl).abs(); sd=np.where(q.side=="BUY",-1,1)
    q["fill"]=cl+sd*sp; q["sl"]=q.fill-sd*d; q["side"]=np.where(q.side=="BUY","SELL","BUY"); return q
run(flip(buy),"SELL where engine said BUY"); run(flip(sell),"BUY where engine said SELL")
rng=np.random.default_rng(0)
g=s.groupby(s.ts.dt.strftime("%Y-%m")).pnl_r.agg(["mean","count"]).round(3); print(g.T.to_string())
