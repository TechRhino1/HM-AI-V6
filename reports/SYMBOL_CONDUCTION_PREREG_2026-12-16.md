# Pre-registration: symbol-specific market conduction (2026-12-16)

**Written before any conduction reading was used to allow or block an order.**
`jarvis/intelligence/symbol_market_conduction.py` implements exactly this document.

## 1. What this is — and is not

It is a **per-symbol market-condition reading** built only from indicators the engine already
computes (`MarketContext.volatility`, `.momentum`, `.structure`, `.session`, `context_quality`,
`live_spread_pips`). It turns them into one score and a `conducive` flag, and journals every
reading to `data/symbol_conduction/<SYMBOL>_<YYYYMMDD>.jsonl`.

It is **not** an edge. The live record currently shows **0 of 21 symbols** eligible
(`tools/research/live_symbol_evidence.py`: none clears n ≥ 30, PF ≥ 1.2, mean R > 0, t ≥ 2).
No condition→outcome relationship has been validated. The conduction gate therefore starts
**OFF** (`VALIDATED = False`): it cannot allow or veto a real order until its own study passes.
Its only honest present use is descriptive — and, once validated, trading *less* in hostile
conditions, which improves P&L when expectancy is negative.

## 2. Frozen scoring (do not tune after seeing outcomes)

Base 50, then:

| Signal | Points |
|---|---|
| ADX ≥ 25 / 20–25 | +2 / +1 |
| abs(DI spread) ≥ 10 | +1 |
| structure bias BULLISH/BEARISH | +1 |
| BOS or CHoCH confirmed | +1 |
| volatility NORMAL / COMPRESSION / EXPANSION / EXTREME | +2 / +1 / −1 / −3 |
| volatility spike breaker | −3 (hard block) |
| excessive broker spread | −3 (hard block) |
| spread / ATR < 8% / > 20% | +2 / −3 (hard block) |
| prime session / Asian or off-hours | +2 / −1 |
| context_quality < 50 | hard block |

Score is clamped to 0–100. `conducive = (no hard block) and score >= 60`.
`CONDUCE_MIN = 60`, `SPREAD_ATR_LIMIT = 0.20`, `HARD_BLOCK_MIN_QUALITY = 50` are frozen here.

## 3. What may change because of this study

Nothing automatically. `gate()` returns `None` while `VALIDATED = False`. Even after validation
it can only **veto** orders in hostile conditions or require a clean score; it never creates a
setup, changes a target, or overrides a risk gate. Promotion is an explicit operator decision.

## 4. Promotion test (frozen; run only on FRESH data)

1. Journaled readings accumulate from 2026-12-16 onward. Each reading must later be joined to
   the trade outcome it preceded; readings with no trade are recorded as no-trade.
2. The study may not be run until **≥ 200 readings per symbol and ≥ 60 distinct days** exist.
3. Hypothesis: trades taken in `conducive = True` states have higher mean R than trades in
   `False` states. Pass requires paired mean difference **t ≥ 2**, both chronological halves
   positive, and deflated Sharpe ≥ 0.95 counting every condition variant tried.
4. Any threshold change (`CONDUCE_MIN`, point weights, spread limit) is a **new hypothesis**:
   new document, new fresh window, no re-cut of the data used to motivate it.
5. If the test fails, `VALIDATED` stays False and the journal simply keeps growing.

## 5. Current state

- Implementation: `jarvis/intelligence/symbol_market_conduction.py`
- Every decision journal row now carries a read-only `market_conduction` field.
- `VALIDATED = False`; `gate()` returns `None`; no order path is changed.
- Tests: `tests/test_symbol_market_conduction.py` (6), plus 97 decision/journal tests pass.

## 6. Honest verdict

This is infrastructure for disciplined evidence, not a profit switch. At present the only
action that improves profit across all symbols is trading **less** — the main engine is off
and no symbol has positive live expectancy. Conduction cannot change that; it can only help
avoid the worst conditions once a fresh condition study earns the right to veto.

## 7. Amendment, 2026-12-16 (audit, before any outcome was looked at)

Two implementation faults, found by reading the first four hours of output. The weights and thresholds in
section 2 are unchanged.

- **Spread / ATR used one pip size (0.0001) for every symbol** and skipped JPY pairs, so gold, silver, crypto and
  indices always read about 0% of ATR: the +2 was always given and the 20% hard block could never fire. It now uses
  each symbol's registered pip size.
- **A reading was written on every scan** to `data/symbol_conduction/` (49,970 rows, 26 MB in four hours), without the
  trade style, so it could not be joined to a trade and 200 "readings" took minutes. The reading now exists only as
  `market_conduction` on the decision-journal row, which is written when a verdict changes and carries the style.

The evidence window restarts when the engine is restarted on this code. The files already in
`data/symbol_conduction/` are not evidence and nothing reads them.
