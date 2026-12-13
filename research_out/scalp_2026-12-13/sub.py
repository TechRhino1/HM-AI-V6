import sys,os; sys.path.insert(0,os.getcwd())
import numpy as np,pandas as pd
from concurrent.futures import ProcessPoolExecutor
from tools.audit_trade_quality import load_symbol,replay,REAL_DIR
from jarvis.backtesting.trade_simulator import Geometry
from jarvis.data.symbol_registry import resolve
W=(1.5,2.5,5.0)
def one(s):
    df,c=load_symbol(s,"M5",365)
    if df is None: return None
    pip=float(resolve(s).pip_size); out=[]
    for w in W:
        t=replay(s,df,c,Geometry(tp_r=w),0.5*pip,0.0,flatten_rollover=True)
        t=t.merge(c.drop_duplicates("bar_idx")[["bar_idx","n_unsoftened_failed","gate_passed","is_actionable","live_takeable","setup_grade","ev","meta_label_prob","mtf_confluence_score","zone"]],on="bar_idx")
        out.append(t.assign(symbol=s,w=w,ts=df.time.to_numpy()[t.bar_idx]))
    return pd.concat(out)
if __name__=="__main__":
    syms=[s for s in sorted(os.listdir(REAL_DIR))]
    with ProcessPoolExecutor(3) as ex: r=[x for x in ex.map(one,syms) if x is not None]
    pd.concat(r,ignore_index=True).to_parquet("D:/HM_V5.0/scratch/scalp13/rows.parquet")
