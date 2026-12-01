# Gold Asia session: the one accepted edge, and how it is deployed (2026-12-01)

Pre-registration: `reports/CALENDAR_EDGES_PREREG_2026-12-01.md`.
Raw result: `reports/calendar_edges_results.json`. This note adds the account-sizing work needed to
trade the accepted rule on the current demo account. It is a risk overlay, not a new edge: the entry
and exit are unchanged.

## The result that was accepted

**R-GOLDASIA:** long gold every broker weekday from 18:00 to 03:00 New York time (01:00-10:00 broker,
New York + 7 h), flat otherwise, no rollover held. Real XM M5 bars 2011-2026, real spread, 0.5 pip
slippage per side, real swap. From `calendar_edges_results.json`:

| measure | value |
|---|---|
| annual return, unit exposure | **+6.64%** |
| t-stat | **+3.40** |
| positive years | **11/16** |
| last 12 months | **+15.26%** |
| since 2019 | **+75.69%** |
| t with spread and slippage doubled | **+2.18** |

The rule came from the literature (CBS thesis 2019; World Gold Council session data), not from a
search on XM data. It was accepted before this deployment note. The other two calendar rules (ECB fix,
turn-of-month) were rejected and dropped.

## Why the current forward test could not trade it

The accepted rule was implemented with a 2.5% catastrophe stop. At 0.01 lot (1 oz) a 2.5% stop is
about **$91** on a $449 account, **20% of equity**, so the risk policy correctly refused every order and
only the shadow layer ran. The minimum lot cannot be reduced: 0.01 lot is the broker minimum.

## The stop that fits the account

The widest stop whose 0.01-lot loss stays inside the gold minimum-lot risk cap (3.5% of equity at
>= $250), capped at 1.0% of price:

```
stop_pct = min(1.0%, 0.98 * 3.5% * equity / (price * 100 * 0.01))
```

At $449 and gold ~$3,639 this is **0.423%** (about $15.4, 3.4% of equity). At >= ~$1,070 equity it
reaches the 1.0% cap. The stop is a risk overlay; the entry/exit window is the pre-registered rule.

Real XM M5, 2011-2026, same cost model, fixed 0.01 lot on $449.36 (no compounding of size):

| stop | ann/unit | t | years + | last 12m | stopped | account ann. | account max DD | worst day |
|---|---|---|---|---|---|---|---|---|
| none | +7.79% | 3.61 | 11/14 | +15.6% | 0.0% | +14.9% | -25.3% | -7.7% |
| **0.423% (deployed at $449)** | **+4.68%** | **2.56** | **11/14** | **+21.0%** | **25.3%** | **+12.8%** | **-34.8%** | **-2.1%** |
| 0.50% | +5.24% | 2.78 | 10/14 | +23.5% | 19.4% | +13.7% | -42.4% | -2.6% |
| 0.75% | +5.72% | 2.86 | 11/14 | +17.7% | 9.3% | +13.3% | -30.1% | -2.8% |
| 1.00% | +6.13% | 2.97 | 10/14 | +14.8% | 4.9% | +13.5% | -30.7% | -3.6% |

Recent window (the current regime): 0.423% stop, 2023-2026 **+43.6%/yr**, max drawdown **-15.0%**,
worst day -$21.7 (4.8% of $449). The 14-year max drawdown includes 2013-2015 and 2020-2022.

### Cost stress

With spread and slippage doubled, the 0.423% stop earns **+1.30%/yr unit, t 0.71, 8/14 years,
last 12 months +19.4%**. It stays positive but is thin: the tight stop has already given up most of
the edge, and doubling costs removes most of the rest. At 0.75%-1.0% the doubled-cost t is 1.17-1.34,
which is why the stop widens automatically as the account grows. This is the honest limit of a $449
account: the edge is real, the account is about 10x too small for its robust version.

## What is deployed

- `jarvis/forward_tests/gold_asia.py` now computes the account-sized stop above, stores it in the
  shadow state, closes the shadow at the stop (or the gapped bid) so shadow and real are comparable,
  and sends the real 0.01-lot demo order with that stop through `gated_forward_entry`.
- The shadow journal `data/forward_tests/gold_asia_shadow.jsonl` is the main forward result. The
  real demo orders are tagged `FT_GAS`.
- The main engine's live dispatch is off (`trading.engine_dispatch = false` in `config/settings.json`).
  The scanner and the radar keep running (so the dashboard and previews stay live), but no engine
  order is sent. The research book shows the engine loses on both train and holdout; with the
  account this small, every 1% min-lot loss is a large fraction of equity. It stays off until a
  style clears a pre-registered out-of-sample test. SCALP is also in `disabled_styles`; the other
  four styles are only blocked from dispatching, not from research.
- The unproven research forward tests (SMC/ESW, trend router, session leads, KN, Donchian) are
  switched off (`forward_tests.legacy_leads = false`) and their four open demo positions were
  closed. They had no accepted edge, and their opposing EURUSD/USDJPY min-lots were paying spread
  to cancel each other. The switches remain so they can be re-enabled deliberately.
- The index dip-buy shadow keeps running (it is the one non-gold rule with a positive, if not
  significant, history), but its real layer is off (`forward_tests.index_dipbuy_real = false`):
  it is not an accepted edge, so it may not open min-lot index positions.

## How the forward test is read

The pre-registered reading is unchanged: after >= 60 shadow trades, keep only if the mean net return
per trade is > 0. The real order layer is read alongside it (mean R after costs, win rate, max
drawdown). One trade per weekday, so 60 trades is about 12 weeks. A positive backtest is not a
promise; this is the smallest live sample that can confirm or refute the rule at this broker.

## Expectations, stated plainly

At today's spread and $449 equity the historical net is about **+4.7%/yr on notional**, which is
**~+12.8%/yr on equity** at the fixed 0.01 lot, with a 14-year max drawdown near **-35%** and a
recent max drawdown near **-15%**. The 20% drawdown guard can halt the book in a bad stretch; that is
the intended protection, not a bug. Do not treat the recent +43%/yr as the expectation: it is the
last three years, not the 14-year record.

The only way to make this materially more robust is more demo equity (>= $1,070 widens the stop to
1%, >= $5,000 makes a 1% stop less than 1% of equity) or a micro/cent account whose minimum gold lot
is smaller. Until then, the system trades the edge that exists rather than adding strategies that
did not survive costs.
