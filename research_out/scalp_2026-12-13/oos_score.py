import sys,os; sys.path.insert(0,os.getcwd())
import numpy as np,pandas as pd
from tools.audit_trade_quality import replay,wilder_atr
from jarvis.backtesting.trade_simulator import Geometry
src=open("D:/HM_V5.0/scratch/scalp13/rep.py").read(); ns={"np":np,"pd":pd}; exec(src[src.index("def seq"):src.index("S=lambda")],ns)
out={}
for y in("2022","2023","2024"):
    df=pd.read_parquet(f"D:/HM_V5.0/scratch/scalp13/bars_{y}.parquet"); df["atr"]=wilder_atr(df); c=pd.read_parquet(f"D:/HM_V5.0/scratch/scalp13/cand_{y}.parquet")
    q=c[c.side=="BUY"].copy(); cl=df.close.to_numpy()[q.bar_idx]; d=(q.fill-q.sl).abs(); q["fill"]=cl-(q.fill-cl).abs(); q["sl"]=q.fill+d; q["side"]="SELL"
    for n,x in(("SELL",c[c.side=="SELL"]),("BUY",c[c.side=="BUY"]),("CONTROL",q)):
        t=replay("XAUUSD",df,x.sort_values("bar_idx"),Geometry(tp_r=2.5),0.005,0.0,flatten_rollover=True)
        t["ts"]=pd.to_datetime(df.time.to_numpy()[t.bar_idx],utc=True); t["day"]=t.ts.dt.date; s=ns["seq"](t); out.setdefault(n,[]).append(s)
        print(f"{y}-12.. {n:8}",ns["st"](s).split(" halves")[0], f"gold {df.close.iloc[0]:.0f}->{df.close.iloc[-1]:.0f}")
for n,v in out.items(): print(f"3 years   {n:8}",ns["st"](pd.concat(v)).split(" halves")[0])
