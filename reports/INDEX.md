# Reports index

One line per report, newest first. Generated from each file's first heading.
Runtime inputs that must stay at their paths: `trade_quality_audit_365d.json` (honest base rates), `mode_backtest_report.json` (mode aggregator).

| Date | Report | Title | Status |
|---|---|---|---|
| 2026-12-17 | [SYSTEM_AUDIT_2026-12-17.md](SYSTEM_AUDIT_2026-12-17.md) | Second audit pass: options ledger scoring, stop-and-reverse, risk count after fills, metals break and dashboard numbers fixed; still no symbol with a proven edge | current |
| 2026-12-16 | [SYSTEM_AUDIT_2026-12-16.md](SYSTEM_AUDIT_2026-12-16.md) | System audit: exits, emergency stop, consensus deadlock and dashboard numbers fixed; no symbol has a proven edge | current |
| 2026-12-16 | [LONG_ONLY_BETA_RESULTS_2026-12-16.md](LONG_ONLY_BETA_RESULTS_2026-12-16.md) | First positive-looking result (buy-and-hold t 2.93, holdout +64.7%) but FAIL: DSR 0.9376 < 0.95 and 1/7 instruments affordable at $419 | current |
| 2026-12-16 | [LONG_ONLY_BETA_PREREG_2026-12-16.md](LONG_ONLY_BETA_PREREG_2026-12-16.md) | Pre-registration: long-only beta book, two variants, costs, sizing and pass rule (frozen before run) | current |
| 2026-12-16 | [SYMBOL_CONDUCTION_PREREG_2026-12-16.md](SYMBOL_CONDUCTION_PREREG_2026-12-16.md) | Pre-registration: per-symbol market-condition score, frozen weights, shadow-only gate and promotion test | current |
| 2026-12-16 | [FRESH_EVIDENCE_AND_EQUITY_GATE_2026-12-16.md](FRESH_EVIDENCE_AND_EQUITY_GATE_2026-12-16.md) | Fresh shadow scan (no promotable rule), live sleeve P&L, and the enforced equity gate on minimum-lot affordability | current |
| 2026-12-16 | [ALLOCATOR_V2_RESULTS_2026-12-16.md](ALLOCATOR_V2_RESULTS_2026-12-16.md) | Allocator v2 validation: FAIL at Gate 1 (gold demoted at replay trade 29), Gate 2 insufficient evidence; no tuning | current |
| 2026-12-16 | [ALLOCATOR_V2_PREREG_2026-12-16.md](ALLOCATOR_V2_PREREG_2026-12-16.md) | Pre-registration: allocator v2 full-verdict prior with fixed fresh-data weight (frozen before code) | current |
| 2026-12-16 | [PROFIT_RESTORE_2026-12-16.md](PROFIT_RESTORE_2026-12-16.md) | Profit audit and restoration: research verdict, engine-dispatch regression, evidence tagging, pre-registered allocator v2 | current |
| 2026-11-29 | [PRODUCTION_READINESS_AUDIT_2026-11-29.md](PRODUCTION_READINESS_AUDIT_2026-11-29.md) | Production readiness audit: safety, measurement parity and per-cell edge (2026-11-29) |  |
| 2026-11-28 | [EXIT_AUDIT_2026-11-27_selection.md](EXIT_AUDIT_2026-11-27_selection.md) | Exit audit selection (2026-11-28) |  |
| 2026-11-27 | [EXIT_AUDIT_2026-11-27.md](EXIT_AUDIT_2026-11-27.md) | Exit audit: profit given back on reversals (2026-11-27, grid finished 2026-11-28) |  |
| 2026-11-27 | [LOSS_ROOT_CAUSE_AUDIT_2026-11-27.md](LOSS_ROOT_CAUSE_AUDIT_2026-11-27.md) | Loss root-cause audit: JARVIS MT5 (2026-11-27) |  |
| 2026-11-26 | [SESSION_LEADS_RESEARCH_2026-11-26.md](SESSION_LEADS_RESEARCH_2026-11-26.md) | Session leads research 2026-11-26 |  |
| 2026-11-26 | [gold_audit_holdout_2026-11-26.md](gold_audit_holdout_2026-11-26.md) | HM Algo — Backtest on Real MT5 Data (730d cache, scored from 2026-05-24) |  |
| 2026-11-26 | [GOLD_AUDIT_2026-11-26.md](GOLD_AUDIT_2026-11-26.md) | Gold (XAUUSD) end-to-end audit — 2026-11-26 |  |
| 2026-11-25 | [MT5_DATA_AUDIT_2026-11-25.md](MT5_DATA_AUDIT_2026-11-25.md) | MT5 data audit — 2026-11-24 21:33 UTC |  |
| 2026-11-25 | [backtest_6month_holdout_calibrator_2026-11-25.md](backtest_6month_holdout_calibrator_2026-11-25.md) | HM Algo — Backtest on Real MT5 Data (730d cache, scored from 2026-05-24) |  |
| 2026-11-25 | [ENGINE_SELECT_AUDIT_2026-11-25.md](ENGINE_SELECT_AUDIT_2026-11-25.md) | Audit + engine-in-the-loop per-symbol calibration, 6-month blind holdout — 2026-11-25 |  |
| 2026-11-24 | [AUDIT_2026-11-24_full_system_and_6m_backtest.md](AUDIT_2026-11-24_full_system_and_6m_backtest.md) | Full-system audit + 6-month per-symbol backtest — 2026-11-24 |  |
| 2026-11-24 | [AUTO_TUNE_RESEARCH_2026-11-24.md](AUTO_TUNE_RESEARCH_2026-11-24.md) | Dynamic auto-tune walk-forward on live trades 2026-11-24 |  |
| 2026-11-24 | [EXIT_LOCK_RESEARCH_2026-11-24.md](EXIT_LOCK_RESEARCH_2026-11-24.md) | Exit research on live trades 2026-11-24 |  |
| 2026-11-24 | [KN_ADAPTIVE_RESEARCH_2026-11-24.md](KN_ADAPTIVE_RESEARCH_2026-11-24.md) | KN Smart TP/SL → KN-Adaptive research (2026-11-24) |  |
| 2026-11-24 | [backtest_6month_holdout_2026-11-24.md](backtest_6month_holdout_2026-11-24.md) | HM Algo — Backtest on Real MT5 Data (730d cache, scored from 2026-05-19) |  |
| 2026-11-24 | [backtest_6month_production_profiles_2026-11-24.md](backtest_6month_production_profiles_2026-11-24.md) | HM Algo — Backtest on Real MT5 Data (730d cache, scored from 2026-05-19) |  |
| 2026-11-23 | [calibration_live_takeable_2026-11-23.md](calibration_live_takeable_2026-11-23.md) | Live-takeable calibration 2026-11-23 |  |
| 2026-11-17 | [TRADE_STARVATION_ROOT_CAUSE_2026-11-17.md](TRADE_STARVATION_ROOT_CAUSE_2026-11-17.md) | Why so few trades, and would more trades make money? (2026-11-17) |  |
| 2026-11-17 | [SMC_ENTRY_EXIT_RESEARCH_2026-11-17.md](SMC_ENTRY_EXIT_RESEARCH_2026-11-17.md) | SMC/ICT entry, multi-timeframe bias and regime-switched exits: research (2026-11-17) |  |
| 2026-11-17 | [RANGE_AND_TRAILING_RESEARCH_2026-11-17.md](RANGE_AND_TRAILING_RESEARCH_2026-11-17.md) | Range S/R trading and the institutional trailing stop: research (2026-11-17) |  |
| 2026-11-17 | [PORTFOLIO_ROUTER_RESEARCH_2026-11-17.md](PORTFOLIO_ROUTER_RESEARCH_2026-11-17.md) | Portfolio router research: trend universe, portfolio, regimes, meta-label (Phase C, 2026-11-17) |  |
| 2026-11-17 | [PHASE0_FIXES_AND_RESEARCH_VERDICTS_2026-11-17.md](PHASE0_FIXES_AND_RESEARCH_VERDICTS_2026-11-17.md) | Phase 0 live-code fixes and research verdicts (2026-11-17) |  |
| 2026-11-17 | [NEWS_RESEARCH_2026-11-17.md](NEWS_RESEARCH_2026-11-17.md) | News filter and news-trading research — 2026-11-17 |  |
| 2026-11-17 | [MTF_ENTRY_RESEARCH_2026-11-17.md](MTF_ENTRY_RESEARCH_2026-11-17.md) | Multi-timeframe entry research and the BTCUSD sell-into-rally (2026-11-17) |  |
| 2026-11-17 | [M1_RESEARCH_2026-11-17.md](M1_RESEARCH_2026-11-17.md) | M1 study: does an M1 entry make money after costs? (2026-11-17) |  |
| 2026-11-16 | [PLATFORM_UPGRADE_2026-11-16.md](PLATFORM_UPGRADE_2026-11-16.md) | HM Algo — platform upgrade report (2026-11-16) |  |
| 2026-11-16 | [GOLD_RESEARCH_2026-11-16.md](GOLD_RESEARCH_2026-11-16.md) | Gold research — 2026-11-16 |  |
| 2026-11-16 | [CRYPTO_GOLD_RESEARCH_2026-11-16.md](CRYPTO_GOLD_RESEARCH_2026-11-16.md) | Crypto + gold strategy research: 2026-11-16 |  |
| 2026-11-16 | [AUDIT_2026-11-16_trading_system.md](AUDIT_2026-11-16_trading_system.md) | HM Algo audit — 2026-11-16 |  |
| 2026-11-07 | [AUDIT_2026-11-07_engineering_safety.md](AUDIT_2026-11-07_engineering_safety.md) | HM-AI / JARVIS — Engineering & Safety Audit |  |
| 2026-10-28 | [backtest_3month_baseline_before_code_fix.md](backtest_3month_baseline_before_code_fix.md) | HM Algo 2.0 — 3-Month Backtest on Real MT5 Data | superseded |
| 2026-10-20 | [backtest_3month_report.md](backtest_3month_report.md) | HM Algo 2.0 — 3-Month Backtest on Real MT5 Data |  |
| 2026-09-24 | [ev_spread_cost_ab_findings.md](ev_spread_cost_ab_findings.md) | EV spread-cost A/B — should `spread_cost` use the real per-bar spread? |  |
| 2026-09-24 | [PROFITABILITY_ROOT_CAUSE.md](PROFITABILITY_ROOT_CAUSE.md) | Making P&L profitable — root-cause analysis and fixes |  |
| 2026-09-23 | [stop_floor_and_spread_calibration_findings.md](stop_floor_and_spread_calibration_findings.md) | Stop-floor reachability & spread-calibration findings |  |
| 2026-09-23 | [stop_floor_ab_findings.md](stop_floor_ab_findings.md) | Stop-Floor A/B/C — does raising the floor actually help? |  |
| 2026-09-23 | [gp11_real_spread_investigation.md](gp11_real_spread_investigation.md) | GP-11 — What happens if the live path is fed the REAL per-bar spread? |  |
| 2026-09-23 | [atr_unit_fix_findings.md](atr_unit_fix_findings.md) | ATR-unit-fix A/B/C — findings |  |
| 2026-09-23 | [FVG_STANDALONE_FINDINGS.md](FVG_STANDALONE_FINDINGS.md) | FVG as a standalone entry trigger — measured verdict |  |
| 2026-09-16 | [project_analysis_and_findings.md](project_analysis_and_findings.md) | HM Algo 2.0 — Complete Project Analysis |  |
| 2026-09-16 | [backtest_3month_report.PREFIX_STALE.md](backtest_3month_report.PREFIX_STALE.md) | HM Algo 2.0 — 3-Month Backtest on Real MT5 Data | superseded |
| 2026-09-16 | [JARVIS_5_1_REPORT.md](JARVIS_5_1_REPORT.md) | HM Algo 2.0 — Exit Geometry, OOS Expectancy & Loss Attribution |  |
| 2026-09-14 | [six_month_multimode_report.md](six_month_multimode_report.md) | Six-Month Multi-Mode Backtest on Real MT5 Data |  |
| 2026-09-14 | [mode_backtest_report.md](mode_backtest_report.md) | Six-Month Multi-Mode Backtest — Real MT5 Data |  |
| 2026-09-12 | [remote_divergence_btcusd_audit.md](remote_divergence_btcusd_audit.md) | Remote Divergence: the Upstream BTCUSD Commit, Audited |  |
| 2026-09-12 | [reachability_margin_sweep.md](reachability_margin_sweep.md) | Reachability Margin: the 75% Win-Rate Objective Was the Problem |  |
| 2026-09-12 | [reachability_guard_before_after.md](reachability_guard_before_after.md) | Reachability Guard: Before / After |  |
| 2026-09-12 | [portfolio_corrected_specs_and_frontier_trap.md](portfolio_corrected_specs_and_frontier_trap.md) | 16-Symbol Portfolio Re-run on Corrected Symbol Specs |  |
| 2026-09-12 | [expectancy_fix_validation.md](expectancy_fix_validation.md) | Expectancy Fix — Validation Report |  |
| 2026-09-12 | [exit_divergence_fix_and_grid_hypothesis.md](exit_divergence_fix_and_grid_hypothesis.md) | Engine/Simulator Exit Divergence: Fixed, and the Grid-Widening Hypothesis Refuted |  |
| 2026-09-12 | [entry_edge_verdict.md](entry_edge_verdict.md) | Stop-Slippage Parity, and the Entry-Edge Verdict |  |
| 2026-09-12 | [entry_edge_attribution.md](entry_edge_attribution.md) | Entry-Edge Attribution — where does the signal actually carry edge? |  |
| 2026-09-12 | [btcusd_183d_failure_analysis_legacy.md](btcusd_183d_failure_analysis_legacy.md) | BTCUSD# — 6-Month Backtest and Trade-Failure Analysis | superseded |
| 2026-09-12 | [SMC_AUDIT.md](SMC_AUDIT.md) | Smart Money Concepts (SMC) — Implementation Audit |  |
