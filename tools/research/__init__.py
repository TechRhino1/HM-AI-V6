"""Research harness: real XM MT5 history -> live-faithful replays -> honest statistics.

    data       loaders on the broker clock (D1 labelled by broker day), broker specs
    replay     trade-by-trade replay on M5/M1 with stops/overlays, booked daily mark-to-market
    stats      OOS/holdout stats, paired differences, deflated Sharpe
    account    minimum-lot feasibility at a given equity
    baselines  the deployed forward-test rules (gold Asia, USDJPY carry, index IBS, index dip-buy)

Absolute t-stats always come from daily mark-to-market returns: booking a multi-day trade on its exit day
hides the open-trade swings (it inflated index dip-buy from t ~1 to 3.7, reports/LOWTF_RESEARCH_2026-12-02.md).
"""
