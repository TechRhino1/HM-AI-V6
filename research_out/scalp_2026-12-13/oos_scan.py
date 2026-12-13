import sys,os; sys.path.insert(0,os.getcwd())
import pandas as pd
from concurrent.futures import ProcessPoolExecutor
Y=[("2022-12-11","2023-12-11"),("2023-12-11","2024-12-11"),("2024-12-11","2025-12-11")]
def one(y):
    from jarvis.backtesting.signal_scan import SignalScanner
    d=pd.read_parquet("D:/HM_V5.0/market_traded/real/XAUUSD/XAUUSD_M5_5475d.parquet"); d["time"]=pd.to_datetime(d.time,utc=True).dt.tz_localize(None)
    d=d[(d.time>=pd.Timestamp(y[0]))&(d.time<pd.Timestamp(y[1]))].reset_index(drop=True)
    d["spread"]=d.spread.mask(d.spread<=0,d.spread[d.spread>0].median())
    n=int(os.environ.get("N","0"))
    if n: d=d.head(n)
    r=SignalScanner(start_bar_idx=60,trade_style="SCALP").scan(d,"XAUUSD"); k="t" if n else ""
    d.to_parquet(f"D:/HM_V5.0/scratch/scalp13/bars{k}_{y[0][:4]}.parquet"); r.candidates.to_parquet(f"D:/HM_V5.0/scratch/scalp13/cand{k}_{y[0][:4]}.parquet")
    return y[0],len(d),len(r.candidates)
if __name__=="__main__":
    import time;t=time.time()
    with ProcessPoolExecutor(3) as ex: print(list(ex.map(one,Y)),round(time.time()-t))
