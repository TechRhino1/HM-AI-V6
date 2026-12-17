# Index iron condor: forward paper test (pre-registered 2026-12-17)

Written before the code and before any result. Paper only: the module has no order code.
Code: `jarvis/markets/condor_paper.py`. Scoreboard: `python -m jarvis.markets.condor_paper`.

## Why

The adviser's ledger shows 36 iron condor ideas averaging +₹1,929 per lot (t 2.75). That record covers five
weeks, exits at mid prices and carries no charges. Index condors with measured exit spreads: 10 ideas, +₹787
per lot, t 0.61. India VIX was above the following month's realised NIFTY volatility on about 80% of 2,427 days
(`MARKETS_MODEL_VALIDATION_2026-11-18.md`), so there is a reason the structure could pay.

**Hypothesis:** selling a one-week, one-sigma iron condor on Indian indices earns a positive return after all
trading costs.

## Data

- Forward only. The cutover is the first engine start that contains this module; its table starts empty.
  **Cutover: 2026-12-17 15:17 IST** (table confirmed empty at 15:23; the first entries can open on 18 December).
- The recorded chains and ledger condors from 18 November to the cutover are **not** evidence, and are not replayed.
- Quotes are the exchange chains the recorder already fetches about every 3 minutes.

## Rules (fixed)

| Item | Rule |
|---|---|
| Symbols | NIFTY, SENSEX, BANKNIFTY. MIDCPNIFTY is left out: the expiry-close source (Yahoo) returns one bar for it. FINNIFTY is left out: too illiquid (see below) |
| Position | One lot, once per (symbol, expiry). No re-entry after an exit |
| Entry | The first live chain between 10:00 and 15:00 IST on a day 3 to 7 calendar days before the nearest expiry |
| Strikes | `strategies.candidates` "Iron condor", unchanged: short strikes one implied sigma from the money, wings half a sigma further |
| Entry price | Sell at the bid, buy at the ask. All four legs need both a bid and an ask, no more than 2% of mid apart (the adviser's existing limit for index options); otherwise wait for the next chain in the window |
| Exit checks | Live chains from 09:20 to 15:30 IST, on the **executable** cost to close: buy shorts at the ask, sell wings at the bid |
| Target | Cost to close is 50% of the credit or less |
| Stop | Cost to close is twice the credit or more. The fill is the quoted cost at that check, however far past the stop |
| Missing quote | A short leg with no ask, or crossed quotes: no exit, the trade stays open. A wing with no bid is worth zero |
| Expiry | Otherwise settled on the index close of the expiry day |
| Engine off | No entry if the window is missed. An open trade exits at the next live chain that meets a rule, or at expiry |

**Set before the cutover, from quote widths only (no result was looked at):** in the recorded chains from 18 November,
the widest condor leg was within 2% on every sampled day for NIFTY (11 of 11), SENSEX (5 of 5) and BANKNIFTY (17 of 17),
and on none of 17 for FINNIFTY (best 6.2%, usually above 50%). A FINNIFTY condor would meet its stop as soon as it
opened, because closing it means crossing that spread.

There is no adviser filter on entry. Whether the adviser would also have passed the condor is stored with each trade as
a label. It is descriptive and cannot change the verdict.

## Costs (zerodha.com/charges, read 2026-12-17)

- Brokerage ₹20 per order: four orders to open, four to close. None at expiry.
- STT: 0.15% of premium on every sale; 0.15% of intrinsic value on a bought option exercised at expiry.
- Exchange charge on premium, both sides: NSE 0.03553%, BSE 0.0325%.
- SEBI ₹10 per crore; stamp duty 0.003% on buys; GST 18% on brokerage, exchange and SEBI charges.
- Stress case: the bid-ask cost of every fill is paid twice.

Not covered: income tax, margin funding, and the chance that one lot does not fill at the quoted price.

## Measure

R = net rupees / the worst loss possible at entry (wing width less credit, times the lot). The unit of evidence is
the **entry week** (the mean R of the trades opened in that ISO week), because the indices move together.
About two new trades open in a normal week, three in the week before a monthly expiry.

## Verdict

Only complete weeks count (every trade opened in that week is closed), taken in order up to the first
week still open. There are two looks, after the first 26
and the first 52 complete weeks: about mid-June and mid-December 2027 if no week is missed.

**Pass** at a look needs all three:
1. t across weeks of at least 2.18 (two looks at 5% overall, Pocock).
2. Positive mean weekly R in the stress case.
3. Mean weekly R still positive after adding one week in which every trade takes its full loss (−1 R). A
   volatility seller looks good until its one bad week, so a quiet period is not enough.

**Fail:**
- At any time, cumulative R of closed trades reaches −3.0 (the test is stopped, for good).
- At week 26, mean weekly R is zero or less.
- At week 52, any pass condition is missing. An inconclusive result is not a pass.

A pass means the rule is worth a review by a person. It never switches on orders.

## What this test can and cannot show

With two or three trades a week, only a large edge clears t 2.18 in a year: the mean week must be about 0.30
standard deviations above zero at 52 weeks, or 0.43 at 26. A small real edge will probably end as "inconclusive". The loss
limit is there to reject a bad rule early.

No parameter here may change after the cutover. Any variant needs its own pre-registration and a new start.
