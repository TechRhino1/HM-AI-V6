# Multi-Style & Symbol-Customized Edge Discovery Results (2026-12-01)

## Why the previous system was not profitable
1. **Legacy SMC / heuristic engine (`engine_dispatch`)**: All four legacy styles lost on both train and holdout on real XM MT5 bars (`FRESH_BASELINE_2026-11-30.md`: `DAY_TRADING` -0.044/-0.049R, `H4_SWING` -0.099/-0.031R, `SWING` -0.022/-0.023R, `SCALP` -0.079/-0.093R).
2. **Swap drag on always-in multi-day trend strategies**: Holding negative-swap Cash CFDs (`-1.74` to `-1.93 bp/day`), Gold long (`-1.93 bp/day`), or Crypto (`-2.7` to `-4.1 bp/day`) overnight wipes out gross trend alpha.
3. **Spread drag on M5 scalping**: Even in peak liquidity windows (`GOLD` Asia M5, `US100`/`US500` US Cash M5, `USDJPY` London M5), M5 mean-reversion/pullback loses `-9.89%` to `-26.40%/yr` (`t = -8.1` to `-42.8`) after XM spreads + 0.5 pip slippage. `SCALP` remains disabled (`disabled_styles: ["SCALP"]`).

## What DOES clear out-of-sample + blind holdout + 1.5x cost stress
Tested on 15 years of real XM MT5 bars (2011–2025 OOS + blind holdout 2025-12-01 → 2026-12-01), zero lookahead, real per-bar spreads (zeros filled with median recorded spread), 0.5 pip slippage/side, and exact XM overnight swaps:

| Style | Symbol | Strategy | OOS Ann | OOS Sharpe | OOS t | Yrs + | Blind Holdout | 1.5x Cost t | $449 Demo Status |
|---|---|---|---|---|---|---|---|---|---|
| `INTRADAY_SESSION` | `GOLD.i#` | `GOLD_ASIA_SESSION` (18:00–03:00 NY long, 0.423% account stop) | +4.68% (raw +6.64%) | +1.05 (raw) | +2.56 (+3.40 raw) | 11/14 | +21.0% | +2.18 (2x raw) | **REAL + SHADOW** (`gold_asia.py`) |
| `SWING` (H1) | `USDJPY#` | `USDJPY_H1_SUPERTREND_CARRY` (SuperTrend(10,3), long-only positive carry) | +4.54% | +0.70 | +2.64 | 9/15 | +2.45% | +2.27 | **REAL + SHADOW** (`usdjpy_carry.py`) |
| `D1_SWING` | `US500Cash#` | `INDEX_IBS_D1` (`IBS < 0.25`, 1.5% stop) | +6.92% | +0.70 | +2.69 | 13/15 | +7.53% | +2.19 (no-stop) | **REAL + SHADOW** (`index_ibs.py`) |
| `D1_SWING` | `US100Cash#` | `INDEX_IBS_D1` (`IBS < 0.25`, 2.5% stop) | +11.26% | +0.89 | +3.43 | 14/15 | +15.65% | +3.93 (no-stop) | **SHADOW** -> auto-real as equity grows |
| `D1_SWING` | `UK100Cash#` | `INDEX_IBS_D1` (`IBS < 0.25`, 2.0% stop) | +5.29% | +0.56 | +2.16 | 10/15 | +14.78% | — | **SHADOW** -> auto-real as equity grows |
| `D1_SWING` | `GER40Cash#` | `INDEX_IBS_D1` (`IBS < 0.25`, 2.5% stop) | +6.22% | +0.53 | +2.02 | 11/15 | +14.91% | — | **SHADOW** -> auto-real as equity grows |

### Combined Multi-Style Portfolio (`GOLD_ASIA` + `USDJPY_ST_CARRY` + `INDEX_IBS`)
- **Sleeve correlations (OOS)**: `GOLD_ASIA` vs `USDJPY_ST_CARRY` = `-0.112`, `GOLD_ASIA` vs `INDEX_IBS` = `-0.014`, `USDJPY_ST_CARRY` vs `INDEX_IBS` = `-0.012`.
- **1x real cost**: **+3.84%/yr** (at 10% vol scaling per sleeve), **Sharpe +1.26**, **t = +5.35**, **14/15 years positive**, **15-yr Max DD -7.00%**, **Blind Holdout +5.68% (Holdout Max DD -1.98%)**.
- **1.5x spread + slippage stress**: **+3.31%/yr**, **Sharpe +1.08**, **t = +4.60**, **13/15 years positive**, **Blind Holdout +5.30%**.

## Deployed Components
- `jarvis/forward_tests/gold_asia.py` (`FT_GAS`, `INTRADAY_SESSION`)
- `jarvis/forward_tests/index_ibs.py` (`FT_IBS`, `D1_SWING`, symbol-customized stops)
- `jarvis/forward_tests/usdjpy_carry.py` (`FT_UJST`, `SWING` H1)
- `config/settings.json`: `gold_asia: true`, `index_ibs: true`, `index_ibs_real: true`, `usdjpy_carry: true`, `engine_dispatch: false`, `disabled_styles: ["SCALP"]`.
