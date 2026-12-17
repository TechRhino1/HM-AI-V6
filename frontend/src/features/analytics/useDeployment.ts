import { usePoll } from "../../lib/hooks";

export interface DeploymentRow {
  symbol: string; refusal: string | null;
  /** What the evidence says when the symbol trades only because the operator overrode it. */
  override?: string | null; geometry_mode?: string; tp_r?: number;
  oos_trades?: number | null; oos_win_rate?: number | null; oos_expectancy_r?: number | null; oos_profit_factor?: number | null;
}
export interface ParityStyle { live: number; replay: number; matched: number; match_pct: number | null;
  live_mix: { strategies: Record<string, number>; buy_pct: number | null }; replay_mix: { strategies: Record<string, number>; buy_pct: number | null } }
/** tools/research/parity_report.py: how many live would-send setups the weekly replay also took. */
export interface Parity { status: string; window?: string; live?: number; replay?: number; matched?: number; match_pct: number | null;
  tolerance_hours?: number; by_style?: Record<string, ParityStyle> }
export interface Deployment { min_oos_expectancy_r: number; min_oos_trades: number; symbols: DeploymentRow[]; parity?: Parity | null }

/** The live deployment gate per symbol (out-of-sample expectancy check). Changes only on recalibration. */
export const useDeployment = () => usePoll<Deployment>("/api/calibration/deployment", 300000);
