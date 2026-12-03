"""Exit-policy comparison: the SAME entries replayed bar by bar under each trailing-stop policy,
through the production jarvis.execution.exit_policy.evaluate_exit (what the live monitor's core and
the backtester call).

Costs as tools/strategy_research.py: entry at the next open (BUY pays the spread), SELL exits pay the
spread, slippage on stop exits, stop checked before target in a bar, gaps through a stop fill at the
open, broker swap per night. A stop moved at a bar's close applies from the next bar.

Entries (fixed rules, no tuning), per symbol: Donchian 20/10 breakouts on H1 (DAY_TRADING exits) and H4
(SWING exits), and range_sr fades on H1, each with a 2.5R target (the live planned RR) unless the
entry carries its own. Policies:
  fixed            stop + target only
  legacy           ExitPolicy.for_symbol(symbol, style): today's BE / partial-lock / milestone /
                   progress-lock / capped ATR trail / time stop stack (partial_executable=False: min lot)
  inst_k{k}        trail_mode="institutional", chandelier k x ATR, same target and time stop
  inst_k3_noTP     institutional k=3 and no target (let the trail end the trade)

Usage:
    python tools/exit_research.py <bars.pkl> <out.json> [SYMBOL ...]
"""
import os, sys, json, pickle, dataclasses
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import strategy_research as sr
import range_research as rr
from jarvis.execution.exit_policy import ExitPolicy, evaluate_exit, _RESOLVED_POLICY_CACHE

TGT_R = 2.5
STYLE = {"H1": "DAY_TRADING", "H4": "SWING"}


def walk_managed(A, i, side, sd, tgt_r, pol, piv_lo, piv_hi):
    """Returns (net R incl. swap, exit bar) or None. pol None = fixed stop/target only."""
    o, h, l, c, spr, atr = A["o"], A["h"], A["l"], A["c"], A["spr"], A["atr"]
    n, j0, slip = len(o), i + 1, A["slip"]
    if j0 >= n:
        return None
    entry = o[j0] + spr[j0] if side == 1 else o[j0]
    init = stop = entry - side * sd
    tgt = entry + side * tgt_r * sd if tgt_r else None
    peak, partial, be = 0.0, False, False

    def fin(px, j):
        nights = A["W"][A["day"][j] - A["d0"]] - A["W"][A["day"][j0] - A["d0"]]
        sw = nights * sr.swap_px(A["info"], side, entry)
        return (side * (px - entry) + sw) / sd, j

    for j in range(j0, n):
        if side == 1:
            if l[j] <= stop:
                return fin(min(o[j], stop) - slip, j)
            if tgt is not None and h[j] >= tgt:
                return fin(tgt, j)
            px, best = c[j], h[j] - entry
        else:
            if h[j] + spr[j] >= stop:
                return fin(max(o[j] + spr[j], stop) + slip, j)
            if tgt is not None and l[j] + spr[j] <= tgt:
                return fin(tgt, j)
            px, best = c[j] + spr[j], entry - (l[j] + spr[j])
        peak = max(peak, best)
        if pol is None:
            continue
        # last confirmed swing beyond entry (BUY: a pivot low; SELL: a pivot high), as the live filter
        pv = piv_lo if side == 1 else piv_hi
        k = np.searchsorted(pv, j - rr.K, side="right")
        struct = None
        if k:
            p = pv[k - 1]
            lvl = l[p] if side == 1 else h[p]
            struct = lvl if p >= j0 and side * (lvl - entry) > 0 else None
        dec = evaluate_exit(side="BUY" if side == 1 else "SELL", entry=entry, initial_sl=init, current_sl=stop,
                            tp=tgt or 0.0, price=px, favorable_dist=max(0.0, side * (px - entry)), atr=atr[j],
                            policy=pol, partial_already_taken=partial, be_already_locked=be,
                            struct_level=struct, partial_executable=False,
                            hold_minutes=(A["tc"][j] - A["to"][j0]) / sr.NS_MIN, peak_favorable_dist=peak)
        if dec.close_position:
            if j + 1 >= n:
                return None
            return fin(o[j + 1] - slip if side == 1 else o[j + 1] + spr[j + 1] + slip, j + 1)
        be = be or dec.be_locked
        partial = partial or any(a.startswith("PARTIAL") for a in dec.actions)
        if dec.new_sl and side * (dec.new_sl - stop) > 0:
            stop = dec.new_sl
    return None


def replay(A, sig, policies, piv):
    """One position at a time, using the FIXED policy's exits to decide occupancy so every policy
    trades exactly the same entries."""
    out = {name: [] for name in policies}
    times, busy = [], -1
    for item in sig:
        i, side, sd = item[:3]
        tg = item[3] if len(item) > 3 else TGT_R
        if i < busy or not sd > 0:
            continue
        base = walk_managed(A, i, side, sd, tg, None, *piv)
        if base is None:
            continue
        res = {}
        for name, (pol, use_tgt) in policies.items():
            w = walk_managed(A, i, side, sd, tg if use_tgt else None, pol, *piv)
            if w is None:
                break
            res[name] = w[0]
        if len(res) != len(policies):
            continue
        for name, r in res.items():
            out[name].append(r)
        times.append(A["t"].iat[i])
        busy = base[1]
    return out, times


def summary(rs, times):
    rs = np.array(rs, float)
    if not len(rs):
        return {"n": 0}
    win, loss = rs[rs > 0], rs[rs <= 0]
    half = len(rs) // 2
    return {"n": int(len(rs)), "exp_r": round(float(rs.mean()), 3), "wr": round(float((rs > 0).mean()), 3),
            "pf": round(float(win.sum() / -loss.sum()), 2) if loss.sum() < 0 else None,
            "avg_win": round(float(win.mean()), 2) if len(win) else 0.0,
            "avg_loss": round(float(loss.mean()), 2) if len(loss) else 0.0,
            "h1": round(float(rs[:half].mean()), 3), "h2": round(float(rs[half:].mean()), 3)}


def policies_for(name, style):
    _RESOLVED_POLICY_CACHE.clear()
    legacy = ExitPolicy.for_symbol(name, trade_style=style)
    inst = lambda k: dataclasses.replace(legacy, trail_mode="institutional", chandelier_atr_mult=k)
    pols = {"fixed": (None, True), "legacy": (legacy, True)}
    for k in (2.0, 2.5, 3.0, 3.5):
        pols[f"inst_k{k}"] = (inst(k), True)
    pols["inst_k3_noTP"] = (inst(3.0), False)
    return pols


def research(data, symbols=None):
    res, pooled = {}, {}
    for name in (symbols or data):
        info, P, slip, weekends, _ = rr.prepare(name, data[name])
        res[name] = {}
        for tf, entry_set in (("H1", "donchian"), ("H4", "donchian"), ("H1", "range_sr")):
            A = sr.arrays(P[tf], info, slip, weekends)
            piv = rr.pivots(A["h"], A["l"])
            piv = (piv[1], piv[0])   # (lows, highs)
            if entry_set == "donchian":
                sig, _ = sr.donchian(A, 20, 10)
                sig = [(i, s, d) for i, s, d in sig]
            else:
                sig = rr.candidates(P, A, tf)[0][1]
            style = STYLE[tf]
            out, times = replay(A, sig, policies_for(name, style), piv)
            key = f"{entry_set}|{tf}|{style}"
            res[name][key] = {p: summary(v, times) for p, v in out.items()}
            for p, v in out.items():
                pooled.setdefault(key, {}).setdefault(p, []).extend(zip(times, v))
            print(name, key, {p: (s["n"], s["exp_r"], s["h1"], s["h2"]) for p, s in res[name][key].items()}, flush=True)
    res["_pooled"] = {}
    for key, by_pol in pooled.items():
        res["_pooled"][key] = {}
        for p, rows in by_pol.items():
            rows.sort(key=lambda x: x[0])
            res["_pooled"][key][p] = summary([r for _, r in rows], [t for t, _ in rows])
    return res


def table(res):
    out = ["| Entries | Policy | n | Exp R | WR | PF | Avg win | Avg loss | 1st half | 2nd half |", "|" + "---|" * 10]
    for key, by_pol in res["_pooled"].items():
        for p, s in by_pol.items():
            if s["n"]:
                out.append(f"| {key} | {p} | {s['n']} | {s['exp_r']:+.3f} | {s['wr']:.0%} | {s['pf']} | "
                           f"{s['avg_win']:+.2f} | {s['avg_loss']:+.2f} | {s['h1']:+.3f} | {s['h2']:+.3f} |")
    return "\n".join(out)


GROUPS = {"crypto": ("BTCUSD", "ETHUSD", "SOLUSD"), "metals": ("XAUUSD", "XAGUSD"),
          "indices": ("GER40", "UK100", "US30", "NAS100")}


def replay_live_trade(t, pol, layer=None):
    """One closed live trade replayed on its real M1 path through evaluate_exit (None = fixed stop/target).
    Pessimistic intrabar order: the adverse extreme is checked before the favourable one. A gap through
    the stop fills at the bar's open when the path carries opens. `layer(t, j, hi, cl, peak)` is a
    position-monitor layer run at each bar after the core: None, ("stop", r) or ("close", r)."""
    sg, e, r, tp_r = t["side"], t["entry"], t["risk"], t["tp_r"]
    stop_r, banked, size, taken, peak = -1.0, 0.0, 1.0, False, 0.0
    opens = t.get("opens")
    for j, (hi, lo, cl) in enumerate(t["path"]):       # path in R: favourable, adverse, close
        if lo <= stop_r:
            return banked + size * (min(opens[j], stop_r) if opens else stop_r)
        if hi >= tp_r:
            return banked + size * tp_r
        peak = max(peak, hi)
        if pol is not None:
            dec = evaluate_exit(side="BUY" if sg == 1 else "SELL", entry=e, initial_sl=e - sg * r,
                                current_sl=e + sg * stop_r * r, tp=e + sg * tp_r * r, price=e + sg * cl * r,
                                favorable_dist=max(0.0, cl * r), atr=r, policy=pol, partial_already_taken=taken,
                                partial_executable=t["splittable"], peak_favorable_dist=max(0.0, peak * r))
            if dec.partial_close_pct and not taken:
                banked += dec.partial_close_pct * cl
                size -= dec.partial_close_pct
                taken = True
            if dec.new_sl:
                stop_r = max(stop_r, sg * (dec.new_sl - e) / r)
            if dec.close_position:
                return banked + size * cl
        act = layer(t, j, hi, cl, peak) if layer else None
        if act and act[0] == "close":
            return banked + size * act[1]
        if act and act[0] == "stop":
            stop_r = max(stop_r, act[1])
    return banked + size * t["path"][-1][2]


# ---- position-monitor layers (jarvis/execution/position_monitor.py), in R at each M1 bar's close ----
# Constants mirror the monitor's; copied, not imported, so the replay keeps measuring the layer as
# specified even if the monitor's shadow-mode work renames them.
NEWS_PRE_S, NEWS_POST_S, NEWS_BANK_R, NEWS_BANK_NOW_R, NEWS_FLOOR_R = 600, 900, 0.60, 0.20, -0.25
WEEKEND_HOUR, WEEKEND_BANK_R, WEEKEND_FLOOR_MIN_R = 20, 0.90, 0.05
SCALP_STAGNATION_S = 2700


def _bar_close(t, j):
    return t["times"][j] + 60


def _event(t, j, post_only=False):
    """The recorded HIGH-impact release whose -10/+15 min window contains bar j's close, if any."""
    tc = _bar_close(t, j)
    return next((ev for ev in t["news"] if (ev if post_only else ev - NEWS_PRE_S) <= tc <= ev + NEWS_POST_S), None)


def layer_news_floor(t, j, hi, cl, peak):
    """Pre/post-release SL floor at -0.25R (+buffer), not on trades < 15 min old, kept >= 0.35R from price."""
    if _event(t, j) is None or _bar_close(t, j) - t["t0"] < 900 or cl < NEWS_FLOOR_R:
        return None
    floor = NEWS_FLOOR_R + max(2.5 * t["pip_r"], 0.05)
    return ("stop", floor) if cl - floor >= max(10 * t["pip_r"], 0.35) else None


def layer_news_bank(t, j, hi, cl, peak):
    """After the release (inside +15 min): close if the peak reached 0.6R and the trade is still >= 0.2R."""
    if _event(t, j, post_only=True) is not None and peak >= NEWS_BANK_R and cl >= NEWS_BANK_NOW_R:
        return ("close", cl)
    return None


def _friday_evening(t, j):
    from datetime import datetime, timezone
    d = datetime.fromtimestamp(_bar_close(t, j), timezone.utc)
    return t["cls"] != "CRYPTO" and d.weekday() == 4 and d.hour >= WEEKEND_HOUR   # crypto trades weekends


def layer_weekend_floor(t, j, hi, cl, peak):
    """Friday >= 20:00 UTC and >= 0.05R: SL to entry + buffer (only below price, as the broker requires)."""
    if not _friday_evening(t, j) or cl < WEEKEND_FLOOR_MIN_R:
        return None
    floor = max(2.5 * t["pip_r"], 0.05)
    return ("stop", floor) if floor < cl else None


def layer_weekend_bank(t, j, hi, cl, peak):
    """Friday >= 20:00 UTC and >= 0.9R: close before the weekend gap."""
    return ("close", cl) if _friday_evening(t, j) and cl >= WEEKEND_BANK_R else None


def layer_tp_zone_harvest(t, j, hi, cl, peak):
    """Price inside the broker's min stop distance of TP: market close. Intrabar, so it fills at the zone
    edge (TP - min stop distance) on the first bar whose high reaches it."""
    edge = t["tp_r"] - t["msd"][j]
    return ("close", edge) if hi >= edge else None


def layer_scalp_stagnation(t, j, hi, cl, peak):
    """SCALP held 45 min at <= 0R: close."""
    if t["style"] == "SCALP" and _bar_close(t, j) - t["t0"] >= SCALP_STAGNATION_S and cl <= 0.0:
        return ("close", cl)
    return None


LAYERS = {"news_floor": layer_news_floor, "news_bank": layer_news_bank,
          "weekend_floor": layer_weekend_floor, "weekend_bank": layer_weekend_bank,
          "tp_zone_harvest": layer_tp_zone_harvest, "scalp_stagnation": layer_scalp_stagnation}


def max_dd(rs):
    eq = np.cumsum(rs)
    return float((np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:] - eq).max()) if len(rs) else 0.0


def top_decile_share(rs):
    """Share of gross winning R made by the best 10% of trades (concentration of the profit)."""
    rs = np.sort(np.asarray(rs, float))[::-1]
    gross = rs[rs > 0].sum()
    return float(rs[:max(1, len(rs) // 10)].clip(min=0).sum() / gross) if gross > 0 else 0.0


def improvement_sr(base, var):
    from jarvis.learning.deflated_sharpe import sharpe_stats
    d = np.asarray(var, float) - np.asarray(base, float)
    return sharpe_stats(d[np.abs(d) > 1e-9])


def layer_stats(base, var, n_trials, trial_srs):
    """Variant vs baseline on the same trades (chronological). PROMOTE needs Delta > 0 in both halves,
    >= 30 affected trades and DSR > 0.95 on the per-trade improvement over the affected trades."""
    from jarvis.learning.deflated_sharpe import deflated_sharpe_ratio
    base, var = np.asarray(base, float), np.asarray(var, float)
    d = var - base
    aff = np.abs(d) > 1e-9
    h = len(d) // 2
    st = improvement_sr(base, var)
    var_srs = float(np.var(trial_srs, ddof=1)) if len(trial_srs) > 1 else 0.0
    dsr = deflated_sharpe_ratio(st["sr"], st["n"], st["skew"], st["kurt"], n_trials, var_srs) if st["n"] >= 3 else float("nan")
    out = dict(n=len(d), affected=int(aff.sum()), exp_base=float(base.mean()), exp_var=float(var.mean()),
               delta=float(d.sum()), delta_h1=float(d[:h].sum()), delta_h2=float(d[h:].sum()),
               delta_per_aff=float(d[aff].mean()) if aff.any() else 0.0,
               top10=top_decile_share(var), dd_base=max_dd(base), dd_var=max_dd(var), sr=st["sr"], dsr=dsr)
    ok = out["delta_h1"] > 0 and out["delta_h2"] > 0 and out["affected"] >= 30 and dsr == dsr and dsr > 0.95
    out["verdict"] = "PROMOTE" if ok else "KEEP SHADOW"
    return out


def load_live_trades(db="data/jarvis_history.db", monitor=False):
    """Closed live demo trades with their real MT5 M1 path (48 h), in R. Read-only; MT5 history only.
    monitor=True (layer replay): 48 h of TRADING bars (so a Friday entry reaches the Monday open), SELL
    paths at the ask (bar spread), bar opens for gap fills, bar times, the broker's min stop distance
    per bar, recorded USD HIGH release times, and the H1 ATR(14) at entry."""
    import sqlite3
    from datetime import datetime, timezone
    import MetaTrader5 as mt5
    from jarvis.data.broker_symbols import resolve_broker_symbol
    from jarvis.data.broker_time import broker_utc_offset
    mt5.initialize()
    off = broker_utc_offset(mt5_module=mt5, symbols=["EURUSD"]) or 0
    if monitor:
        from jarvis.data.symbol_registry import resolve as reg
        from jarvis.market.news import USD_AFFECTED, _USD_HISTORY_PATH
        news = sorted(datetime.fromisoformat(ev["utc_iso"]).timestamp() for ev in
                      json.load(open(_USD_HISTORY_PATH, encoding="utf-8"))["events"] if ev.get("impact") == "HIGH")
        spec = {}
    rows = sqlite3.connect(f"file:{db}?mode=ro", uri=True).execute(
        "SELECT symbol, action, entry_price, sl, tp, exit_price, timestamp, volume, "
        "COALESCE(trade_style,''), COALESCE(strategy,''), COALESCE(session_name,''), closed_at FROM executed_trades "
        "WHERE closed_at IS NOT NULL AND realized_pnl IS NOT NULL AND exit_price IS NOT NULL AND sl > 0 "
        "AND entry_price <> sl AND execution_mode = 'demo' AND COALESCE(regime,'') != 'FORWARD_TEST' "
        "ORDER BY timestamp").fetchall()
    trades = []
    for sym, side, e, s_, tp, x, ts, vol, style, strat, sess, closed in rows:
        t0 = datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp() + off
        bsym = resolve_broker_symbol(sym, mt5_module=mt5) or sym
        bars = mt5.copy_rates_range(bsym, mt5.TIMEFRAME_M1, datetime.fromtimestamp(t0 + 60, timezone.utc),
                                    datetime.fromtimestamp(t0 + (120 if monitor else 48) * 3600, timezone.utc))
        if bars is None or not len(bars):
            continue
        bars = bars[:2880] if monitor else bars
        sg, r = (1 if side == "BUY" else -1), abs(e - s_)
        hi_k, lo_k = ("high", "low") if sg == 1 else ("low", "high")
        t = dict(sym=sym, side=sg, entry=e, risk=r, actual=sg * (x - e) / r,
                 tp_r=sg * (tp - e) / r if tp and sg * (tp - e) > 0 else 2.0,
                 splittable=(vol or 0) >= 0.02, ts=ts, style=style.upper(), strategy=strat,
                 session=sess, closed_at=closed, hour=datetime.fromisoformat(ts.replace("Z", "+00:00")).hour,
                 path=[(sg * (b[hi_k] - e) / r, sg * (b[lo_k] - e) / r, sg * (b["close"] - e) / r) for b in bars])
        if monitor:
            if bsym not in spec:
                si = mt5.symbol_info(bsym)
                spec[bsym] = (si.point, max(si.trade_stops_level, si.trade_freeze_level)) if si else (0.0, 0)
            point, lvl = spec[bsym]
            if not point:
                continue
            ask = [b["spread"] * point / r if sg == -1 else 0.0 for b in bars]   # a SELL closes at the ask
            t["path"] = [(a - s, b - s, c - s) for (a, b, c), s in zip(t["path"], ask)]
            t["opens"] = [sg * (b["open"] - e) / r - s for b, s in zip(bars, ask)]
            t["times"] = [int(b["time"]) - off for b in bars]
            t["t0"] = t0 - off
            t["msd"] = [max(lvl, 2 * int(b["spread"]), 10) * point / r for b in bars]   # monitor's min_stop_pts
            canon = reg(sym)
            t["pip_r"], t["cls"] = canon.pip_size / r, str(canon.asset_class).split(".")[-1].upper()
            t["news"] = [ev for ev in news if t["times"][0] - 3600 <= ev <= t["times"][-1] + 3600] \
                if canon.canonical.upper() in USD_AFFECTED else []
            h1 = mt5.copy_rates_from(bsym, mt5.TIMEFRAME_H1, datetime.fromtimestamp(t0, timezone.utc), 15)
            if h1 is None or len(h1) < 15:
                continue
            tr = np.maximum(h1["high"][1:], h1["close"][:-1]) - np.minimum(h1["low"][1:], h1["close"][:-1])
            t["atr_r"] = float(tr.mean()) / r
        trades.append(t)
    mt5.shutdown()
    # A stop a fraction of a pip from entry (corrupt or mis-recorded sl) turns ordinary moves into
    # 50-400R and swamps every total: keep risk >= 25% of the symbol's median and a planned target <= 10R.
    import statistics
    med = {s: statistics.median(t["risk"] for t in trades if t["sym"] == s) for s in {t["sym"] for t in trades}}
    kept = [t for t in trades if t["risk"] >= 0.25 * med[t["sym"]] and t["tp_r"] <= 10]
    print(f"live trades: {len(kept)} kept, {len(trades) - len(kept)} dropped (stop too close to entry)")
    return kept


def live_trades_main(out_md):
    """Actual exits vs fixed stop/target vs legacy core vs the institutional lock on the live trades."""
    from datetime import datetime, timezone
    from jarvis.execution.exit_policy import institutional_lock
    trades = load_live_trades()
    legacy = ExitPolicy()
    pols = {"actual": "actual", "fixed stop/target": None, "legacy core": legacy,
            "institutional lock": institutional_lock(legacy),
            # trading.exit_hold_symbols: those symbols hold to their original stop/target
            "lock + hold list": lambda t: institutional_lock(legacy, hold=t["sym"] in hold)}
    from jarvis.config.settings import SETTINGS
    hold = {str(s).upper() for s in (SETTINGS.trading.exit_hold_symbols or [])}
    n, h = len(trades), len(trades) // 2
    lines = [f"# Exit research on live trades {datetime.now(timezone.utc):%Y-%m-%d}", "",
             f"{n} closed live demo trades, real MT5 M1 bars (48 h each), replayed through `evaluate_exit`. "
             "R per trade; pessimistic intrabar order (adverse before favourable). The legacy core excludes the "
             "monitor's live-only layers, which only the `actual` row includes.", "",
             "| Exits | Total R | Avg R | Win % | 1st half | 2nd half | " + " | ".join(GROUPS) + " | FX |",
             "|---|---|---|---|---|---|" + "---|" * (len(GROUPS) + 1)]
    for name, pol in pols.items():
        v = [t["actual"] if pol == "actual" else replay_live_trade(t, pol(t) if callable(pol) else pol) for t in trades]
        grp = [sum(x for x, t in zip(v, trades) if t["sym"] in g) for g in GROUPS.values()]
        fx = sum(x for x, t in zip(v, trades) if not any(t["sym"] in g for g in GROUPS.values()))
        lines.append(f"| {name} | {sum(v):+.1f} | {sum(v) / max(n, 1):+.3f} | {sum(x > 0 for x in v) / max(n, 1) * 100:.0f} | "
                     f"{sum(v[:h]):+.1f} | {sum(v[h:]):+.1f} | " + " | ".join(f"{g:+.1f}" for g in grp) + f" | {fx:+.1f} |")
    open(out_md, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def auto_tune_main(out_md):
    """Walk-forward check of the DYNAMIC auto-tune on the live trades: before each entry, select
    symbols with AutoTuneEngine.dynamic_select from closes known at that moment only (hysteresis
    carried over), and score the trades it would have kept vs all trades, by half. It can only
    filter what was traded: symbols it would have added never traded, so they are not scored."""
    from datetime import datetime, timezone
    from jarvis.execution.exit_policy import institutional_lock
    from jarvis.intelligence.auto_tune_engine import AutoTuneEngine, dynamic_score
    from jarvis.intelligence.winrate_targeting import load_profiles
    from jarvis.config.settings import SETTINGS
    trades = load_live_trades()
    dt = lambda x: datetime.fromisoformat(str(x).replace("Z", "+00:00").replace(" ", "T"))
    for t in trades:
        t["_open"], t["_close"] = dt(t["ts"]), dt(t["closed_at"])
    hold = {str(x).upper() for x in (SETTINGS.trading.exit_hold_symbols or [])}
    legacy = ExitPolicy()
    for t in trades:
        t["lock_r"] = replay_live_trade(t, institutional_lock(legacy, hold=t["sym"] in hold))
    import jarvis.intelligence.auto_tune_engine as ate
    profs = load_profiles()
    priors = {k.upper(): float(p.oos_expectancy_r) for k, p in profs.items()}
    prior_ns = {k.upper(): int(p.oos_trades or 0) for k, p in profs.items()}
    syms = sorted({t["sym"] for t in trades} | set(priors))
    window = int(getattr(SETTINGS.trading, "quarantine_window", 30) or 30)

    def walk(prior_map, learn="actual", by_sample=False, enter=None):
        old_enter = ate.DYN_ENTER_R
        ate.DYN_ENTER_R = old_enter if enter is None else enter
        on, kept = set(syms), []
        try:
            return _walk(prior_map, learn, by_sample, on, kept)
        finally:
            ate.DYN_ENTER_R = old_enter

    def _walk(prior_map, learn, by_sample, on, kept):
        for t in trades:
            done = [u for u in trades if u["_close"] < t["_open"]]
            cands = []
            for s_ in syms:
                rs = [u[learn] for u in done if u["sym"] == s_][-window:]
                cands.append(dict(symbol=s_, confluence=50.0, ev=0.0, is_open=True, is_spread_spiked=False,
                                  spread_pips=0.0, max_spread=0.0,
                                  **dynamic_score(len(rs), sum(rs) / len(rs) if rs else 0.0, prior_map.get(s_),
                                                  prior_ns.get(s_) if by_sample else None)))
            on, _ = AutoTuneEngine.dynamic_select(cands, on)
            kept.append(t["sym"] in on)
        return kept

    n, h = len(trades), len(trades) // 2
    lines = [f"# Dynamic auto-tune walk-forward on live trades {datetime.now(timezone.utc):%Y-%m-%d}", "",
             f"{n} clean closed live demo trades. Before each entry, DYNAMIC selects symbols from the closes known "
             "at that moment. `actual R` is what each trade made; `lock R` is the same trade under the shipped "
             "exits (lock + hold list). Priors are the calibrated profiles of 2026-11-19 (730 days of bars, which "
             "overlaps this period); the live-only row uses no prior.", "",
             "| Selection | trades kept | actual R | 1st half | 2nd half | lock R | 1st half | 2nd half |",
             "|---|---|---|---|---|---|---|---|"]
    for name, kept in (("all symbols (today)", [True] * n), ("DYNAMIC (priors + live)", walk(priors)),
                       ("DYNAMIC (live only)", walk({})),
                       # the ledger from now on records the shipped exits, so learn from those R
                       ("DYNAMIC (priors + live, learns lock R)", walk(priors, "lock_r")),
                       ("DYNAMIC (live only, learns lock R)", walk({}, "lock_r")),
                       # 2026-12-02: the prior weighs as its own OOS sample (capped at K), and ENTER at 0R
                       ("DYNAMIC (prior by sample, learns lock R)", walk(priors, "lock_r", by_sample=True)),
                       ("DYNAMIC (prior by sample, learns lock R, ENTER 0R)",
                        walk(priors, "lock_r", by_sample=True, enter=0.0)),
                       ("DYNAMIC (prior by sample, actual R, ENTER 0R)",
                        walk(priors, "actual", by_sample=True, enter=0.0))):
        row = [name, f"{sum(kept)}/{n}"]
        for key in ("actual", "lock_r"):
            v = [t[key] if k else 0.0 for t, k in zip(trades, kept)]
            row += [f"{sum(v):+.1f}", f"{sum(v[:h]):+.1f}", f"{sum(v[h:]):+.1f}"]
        lines.append("| " + " | ".join(row) + " |")
    open(out_md, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    print("\n".join(lines))


def edge_rows(trades, key, ks=(15, 60, 240)):
    """Entry quality (Faith): mean MFE and mean MAE over the first k M1 bars in ATR(14,H1) units, and the
    edge ratio mean MFE / mean MAE, per group. Independent of the exits."""
    out = []
    for g in sorted({key(t) for t in trades}):
        ts = [t for t in trades if key(t) == g]
        row = [g, str(len(ts))]
        for k in ks:
            mfe = np.mean([max(0.0, max(p[0] for p in t["path"][:k])) / t["atr_r"] for t in ts])
            mae = np.mean([max(0.0, -min(p[1] for p in t["path"][:k])) / t["atr_r"] for t in ts])
            row.append(f"{mfe:.2f} / {mae:.2f} / {mfe / mae:.2f}" if mae > 0 else f"{mfe:.2f} / 0 / -")
        out.append("| " + " | ".join(row) + " |")
    return out


def monitor_layers_main(out_md, db):
    """Each position-monitor layer as a counterfactual: baseline = the live core (institutional lock +
    trading.exit_hold_symbols) without the layer, variant = baseline + the layer, same trades and bars."""
    from datetime import datetime, timezone
    from jarvis.execution.exit_policy import institutional_lock
    from jarvis.config.settings import SETTINGS
    trades = load_live_trades(db, monitor=True)
    # The first bar after entry already opening beyond the stop means the recorded entry/time does not
    # match the broker's bars (the old replay filled these at the stop, the open would invent a gap loss).
    misaligned = [t for t in trades if t["opens"][0] <= -1.0]
    trades = sorted((t for t in trades if t["opens"][0] > -1.0), key=lambda t: t["t0"])
    mis_days = (min(t["ts"] for t in misaligned)[:10], max(t["ts"] for t in misaligned)[:10]) if misaligned else ("", "")
    hold = {str(s).upper() for s in (SETTINGS.trading.exit_hold_symbols or [])}
    legacy = ExitPolicy()
    pol = lambda t: institutional_lock(legacy, hold=t["sym"] in hold)
    base = [replay_live_trade(t, pol(t)) for t in trades]
    var = {name: [replay_live_trade(t, pol(t), fn) for t in trades] for name, fn in LAYERS.items()}
    srs = [improvement_sr(base, v)["sr"] for v in var.values()]
    stats = {name: layer_stats(base, v, len(LAYERS), srs) for name, v in var.items()}
    n, h = len(trades), len(trades) // 2
    day = lambda s: datetime.fromtimestamp(s, timezone.utc).strftime("%Y-%m-%d")
    style = lambda t: t["style"] or "UNTAGGED"
    nw_ev = sorted({ev for t in trades for ev in t["news"]})
    nw_hit = {name: sum(1 for t, b, v in zip(trades, base, var[name]) if abs(v - b) > 1e-9) for name in ("news_floor", "news_bank")}
    L = [f"# Position-monitor layer replay {datetime.now(timezone.utc):%Y-%m-%d}", "",
         f"{n} closed live demo trades ({day(trades[0]['t0'])} to {day(trades[-1]['t0'])}, `{db}` read-only), each "
         "replayed on its real MT5 M1 bars: 48 h of trading bars from entry (so Friday entries carry through the "
         "real Friday-close to Monday-open gap), adverse extreme before favourable inside a bar, a gap through the "
         "stop fills at the bar open, SELL paths at the ask (bar spread), layer market closes at the bar close "
         "(TP-zone harvest at the zone edge). Costs are spread and gaps only: no commission or extra slippage, "
         "and the broker min stop distance uses today's `trade_stops_level`/`trade_freeze_level`. "
         f"{len(misaligned)} more trades ({mis_days[0]} to {mis_days[1]}) are excluded: the first M1 bar after "
         "the recorded entry already opens beyond the stop, so the recorded entry/time does not match the broker's "
         "bars (the earlier live-trade report scored these at exactly -1R).", "",
         f"**Baseline** = live core: `institutional_lock`, hold list {sorted(hold)} to the original stop/target. "
         "**Variant** = baseline + one layer. Halves are chronological by entry "
         f"(H1 = first {h} trades). Affected = trades whose R changes.", "",
         f"Baseline: total {sum(base):+.1f}R, expectancy {np.mean(base):+.3f}R, H1 {sum(base[:h]):+.1f} / H2 "
         f"{sum(base[h:]):+.1f}, top-decile share {top_decile_share(base):.0%}, MaxDD {max_dd(base):.1f}R. "
         f"(Recorded actual exits on the same trades: {sum(t['actual'] for t in trades):+.1f}R.)", "",
         "| Layer | Affected | Exp R base -> variant | Delta R | Delta H1 | Delta H2 | Delta / affected | "
         "Top-decile share | MaxDD base -> variant | DSR | Verdict |", "|" + "---|" * 11]
    for name, s in stats.items():
        verdict = s["verdict"]
        if name.startswith("news") and verdict == "PROMOTE":
            verdict = "PROMOTE (USD subset only)"
        L.append(f"| {name} | {s['affected']} | {s['exp_base']:+.3f} -> {s['exp_var']:+.3f} | {s['delta']:+.1f} | "
                 f"{s['delta_h1']:+.1f} | {s['delta_h2']:+.1f} | {s['delta_per_aff']:+.3f} | {s['top10']:.0%} | "
                 f"{s['dd_base']:.1f} -> {s['dd_var']:.1f} | {s['dsr']:.2f} | **{verdict}** |")
    L += ["", "PROMOTE needs Delta > 0 in both halves, >= 30 affected trades and DSR > 0.95. DSR is the deflated "
          "Sharpe (`jarvis/learning/deflated_sharpe.py`) of the per-trade improvement (variant - baseline) over the "
          f"affected trades, against the expected best of {len(LAYERS)} trials (the layers tested here) with the "
          "variance of their improvement Sharpes. Top-decile share = share of the variant's gross winning R made by "
          "its best 10% of trades.", ""]
    for title, key in (("style", style), ("asset class", lambda t: t["cls"])):
        groups = sorted({key(t) for t in trades})
        L += [f"## Delta R by {title} (affected trades in brackets)", "",
              f"| Layer | " + " | ".join(f"{g} (n={sum(key(t) == g for t in trades)})" for g in groups) + " |",
              "|---|" + "---|" * len(groups)]
        for name, v in var.items():
            cells = []
            for g in groups:
                d = [x - b for t, x, b in zip(trades, v, base) if key(t) == g]
                cells.append(f"{sum(d):+.1f} ({sum(abs(x) > 1e-9 for x in d)})")
            L.append(f"| {name} | " + " | ".join(cells) + " |")
        L.append("")
    head = "| {} | n | MFE / MAE / edge @15 bars | @60 bars | @240 bars |"
    L += ["## Entry quality: MFE / MAE (ATR(14, H1) units) and edge ratio at fixed M1 bar counts", "",
          "Mean MFE / mean MAE over the first k bars after entry; edge ratio > 1 means entries move further "
          "for than against. Exits do not affect it.", "", head.format("Symbol"), "|---|---|---|---|---|"]
    L += edge_rows(trades, lambda t: t["sym"])
    L += ["", head.format("Style"), "|---|---|---|---|---|"] + edge_rows(trades, style)
    L += ["", "## Data limits", "",
          f"- News layers: the only recorded calendar with exact historical release times is `data/news_history_usd.json` "
          f"(USD NFP / CPI / FOMC, built from BLS and Fed schedules). {len(nw_ev)} of those releases fall inside the "
          f"replayed trades' windows; news_floor changed {nw_hit['news_floor']} trades and news_bank {nw_hit['news_bank']}. "
          "The live feed also de-risks on other HIGH events (EUR, GBP, JPY, ... and other USD releases) whose historical "
          "times were not recorded, so that part of both news layers is UNTESTABLE and no time was invented for it.",
          "- Weekend layers exclude crypto (it trades through the weekend); the live `_weekend_verdict` does not.",
          "- weekend_floor is replayed for any trade >= 0.05R on Friday evening, including those >= 0.9R that the live "
          "code would hand to weekend_bank instead.",
          "- Trades are scored over their first 48 trading hours, as in the earlier live-trade exit research; a "
          "trade still open then is marked at that bar's close.", "",
          "Re-run: `python tools/exit_research.py --monitor-layers <out.md> [db]`."]
    open(out_md, "w", encoding="utf-8").write("\n".join(L) + "\n")
    print("\n".join(L))
    return stats


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "--monitor-layers":
        return monitor_layers_main(sys.argv[2] if len(sys.argv) > 2 else "reports/MONITOR_LAYER_REPLAY.md",
                                   sys.argv[3] if len(sys.argv) > 3 else "data/jarvis_history.db")
    if len(sys.argv) > 1 and sys.argv[1] == "--auto-tune":
        return auto_tune_main(sys.argv[2] if len(sys.argv) > 2 else "reports/AUTO_TUNE_RESEARCH.md")
    if len(sys.argv) > 1 and sys.argv[1] == "--live-trades":
        return live_trades_main(sys.argv[2] if len(sys.argv) > 2 else "reports/EXIT_LOCK_RESEARCH.md")
    res = research(pickle.load(open(sys.argv[1], "rb")), sys.argv[3:] or None)
    json.dump(res, open(sys.argv[2], "w"), indent=1, default=str)
    print(table(res))


if __name__ == "__main__":
    main()
