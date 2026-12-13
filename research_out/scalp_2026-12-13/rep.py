import numpy as np,pandas as pd
r=pd.read_parquet("D:/HM_V5.0/scratch/scalp13/rows.parquet"); r["day"]=pd.to_datetime(r.ts).dt.date
def seq(g):  # one open trade at a time per symbol
    k=[];e=-1
    for i,(b,x) in enumerate(zip(g.bar_idx.to_numpy(),g.exit_idx.to_numpy())):
        if b>=e: k.append(i);e=x
    return g.iloc[k]
def st(g):
    if len(g)<20: return f"n={len(g)}"
    d=g.groupby("day").pnl_r.agg(["sum","count"]); m=g.pnl_r.mean(); n=len(g); G=len(d)
    se=np.sqrt(((d["sum"]-m*d["count"])**2).sum()*G/max(G-1,1))/n
    h=pd.to_datetime(g.ts)<pd.Timestamp("2026-06-12",tz=pd.to_datetime(g.ts).dt.tz)
    return f"n={n:6d} gross={(g.pnl_r+g.cost_r).mean():+.3f} cost={g.cost_r.mean():.3f} net={m:+.3f} t={m/se:+.2f} win={(g.pnl_r>0).mean():.2f} halves={g.pnl_r[h].mean():+.3f}/{g.pnl_r[~h].mean():+.3f}"
S=lambda q:pd.concat([seq(g) for _,g in q.groupby("symbol")]) if len(q) else q
for w in (1.5,2.5,5.0):
    a=r[r.w==w]; print(f"\n== target {w}R, one trade at a time"); print("ALL   ",st(S(a)))
    for s,g in a.groupby("symbol"): print(f"{s:7}",st(S(g)))
a=r[r.w==2.5]; print("\n== engine's own filters, 2.5R")
print("columns",{c:a[c].value_counts().head(6).to_dict() for c in("n_unsoftened_failed","gate_passed","is_actionable","live_takeable","setup_grade")})
for name,q in {"live_takeable":a[a.live_takeable.astype(bool)],"gate_passed":a[a.gate_passed.astype(bool)],"actionable":a[a.is_actionable.astype(bool)],**{f"failed<={k}":a[a.n_unsoftened_failed<=k] for k in(0,1,2,3)}}.items(): print(f"{name:14}",st(S(q)))
print("\n== cost share of stop"); 
for lo,hi in((0,.02),(.02,.05),(.05,.08),(.08,.15),(.15,9)): print(lo,hi,st(S(a[(a.cost_r>=lo)&(a.cost_r<hi)])))
print("\n== gold / NAS100 by side and target")
for s in("XAUUSD","NAS100"):
    for w in(2.5,5.0):
        for d in("BUY","SELL"): print(s,w,d,st(S(r[(r.symbol==s)&(r.w==w)&(r.side==d)])))
