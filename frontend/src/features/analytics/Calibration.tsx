import { usePoll } from "../../lib/hooks";
import { ago, fixed, isNum, num, pct, rMult, tone } from "../../lib/format";
import { Badge, Card, Empty, ErrorNote, Loading, Stat } from "../../components/ui";
import { useDeployment } from "./useDeployment";
import { ParityNote, ScalpConditions, StrategyRecord, type CondRow, type StrategyRow } from "./CalibrationTables";

/** /api/intelligence/calibration: the daily calibration file (measured), or status NO_DATA before its first run. */
export interface ModelCal {
  status: "OK" | "NO_DATA"; setting?: string; start?: string | null; run_at?: string | null;
  scored?: { setups: number; done: number; ready: number } | null;
  reliability: { n?: number; base_rate?: number; brier?: number; brier_base?: number;
    bins?: { lo: number; hi: number; n: number; predicted: number; actual: number }[] };
  styles: Record<string, { n: number; mean_r: number; t: number; win_rate: number; avg_win: number; avg_loss: number }>;
  switch?: { enforce: boolean; refused_n: number; refused_mean_r: number; refused_t: number; need_n: number; need_t: number } | null;
  earned?: string[];
  strategies?: StrategyRow[]; scalp_conditions?: Record<string, CondRow[]>; paper_only_strategies?: string[];
  honest_base_rates: Record<string, { symbol: string; style: string; window_days: number; sample_size: number; measured_winrate: number; profit_factor: number; expectancy_r: number; break_even_wr: number }>;
}
/** Where the automatic calibration stands, in words. */
export function calibrationState(c: Pick<ModelCal, "setting" | "switch">): { value: string; hint: string } {
  const sw = c.switch;
  if (c.setting === "off") return { value: "Off", hint: "trading.calibration is off" };
  if (!sw) return { value: "No run yet", hint: "the daily job has not written a result" };
  const record = `${sw.refused_n} of ${sw.need_n} refused paper trades, average ${rMult(sw.refused_mean_r)}`;
  if (sw.enforce && c.setting !== "shadow") return { value: "On (demo)", hint: `refusing losing symbol and style cells · ${record}` };
  return { value: "On paper", hint: `${record} · switches on at ${sw.need_n} with t ${sw.need_t} or lower` };
}
interface Reliability { styles: { style: string; expectancy_r: number; trades: number; profit_factor: number; win_rate_pct: number; weight: number; source: string }[] }

/** Is the system allowed to trade (deployment gate), and can its probabilities be trusted (model calibration)? */
export function Calibration() {
  const dep = useDeployment();
  const cal = usePoll<ModelCal>("/api/intelligence/calibration", 300000);
  const rel = usePoll<Reliability>("/api/intelligence/reliability", 300000);
  const rows = dep.data?.symbols || [];
  const passing = rows.filter((r) => !r.refusal && !r.override).length;
  const overridden = rows.filter((r) => !r.refusal && r.override).length;

  return (
    <>
      <Card title="Live deployment gate"
        sub={dep.data ? `A symbol may trade only with out-of-sample expectancy ≥ ${rMult(dep.data.min_oos_expectancy_r)} over ≥ ${dep.data.min_oos_trades} trades` : undefined}
        actions={dep.data && <Badge tone={passing ? "up" : "down"} dot>{passing} of {rows.length} cleared{overridden ? `, ${overridden} on demo override` : ""}</Badge>} flush>
        <ErrorNote error={dep.error} onRetry={dep.reload} />
        {dep.data && <ParityNote parity={dep.data.parity} />}
        {dep.loading && !dep.data ? <Loading /> : !rows.length ? <Empty title="No calibrated profiles" /> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Symbol</th><th>Status</th><th>Exit geometry</th><th className="r">Target</th><th className="r">OOS trades</th><th className="r">OOS win rate</th><th className="r">OOS expectancy</th><th className="r">OOS PF</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.symbol}>
                    <td><b>{r.symbol}</b></td>
                    <td style={{ whiteSpace: "normal", maxWidth: 320 }}>
                      {r.refusal ? <span title={r.refusal}><Badge tone="down">Blocked</Badge> <span className="faint" style={{ fontSize: 12 }}>{r.refusal.replace(/^[A-Z_]+:\s*/, "")}</span></span>
                        : r.override ? <span title={r.override}><Badge tone="warn">Demo override</Badge> <span className="faint" style={{ fontSize: 12 }}>{r.override.replace(/^[A-Z_]+:\s*/, "")}</span></span>
                        : <Badge tone="up">Cleared</Badge>}
                    </td>
                    <td className="muted">{r.geometry_mode || "—"}</td>
                    <td className="num">{r.tp_r ? `${fixed(r.tp_r, 1)}R` : "—"}</td>
                    <td className="num">{num(r.oos_trades, 0)}</td>
                    <td className="num">{isNum(r.oos_win_rate) ? pct(r.oos_win_rate * 100, 1) : "—"}</td>
                    <td className={`num ${tone(r.oos_expectancy_r)}`}>{rMult(r.oos_expectancy_r)}</td>
                    <td className="num">{fixed(r.oos_profit_factor, 2)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>

      <ErrorNote error={cal.error} onRetry={cal.reload} />
      {cal.data && cal.data.status !== "OK" && <Card title="Probability calibration"><Empty title="No calibration run yet">The daily calibration job writes the measured numbers; nothing is shown until it has run.</Empty></Card>}
      {cal.data && cal.data.status === "OK" && (() => {
        const r = cal.data.reliability, st = calibrationState(cal.data);
        const worse = (r.brier ?? 0) >= (r.brier_base ?? 0);
        return (
          <div className="grid cols-4">
            <Stat label="Engine win probability" value={worse ? "worse than the average guess" : "better than the average guess"} tone={worse ? "down" : "up"}
              hint={`measured on ${num(r.n, 0)} scored setups`} />
            <Stat label="Error score (Brier)" value={fixed(r.brier, 3)} tone={worse ? "down" : "up"}
              hint={`always guessing the average: ${fixed(r.brier_base, 3)} · lower is better`} />
            <Stat label="Automatic calibration" value={st.value} hint={st.hint} />
            <Stat label="Last run" value={ago(cal.data.run_at)} hint={`${num(cal.data.scored?.ready, 0)} would-send setups scored on real prices`} />
          </div>
        );
      })()}

      {cal.data?.status === "OK" && (
        <Card title="Measured result per style" sub="Every setup the engine would have sent, scored on real prices, net of spread" flush>
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Style</th><th className="r">Trades</th><th className="r">Win rate</th><th className="r">Average win</th><th className="r">Average loss</th><th className="r">Average result</th><th className="r">t</th></tr></thead>
              <tbody>
                {Object.entries(cal.data.styles).map(([style, v]) => (
                  <tr key={style}>
                    <td><b>{style.replace(/_/g, " ").toLowerCase()}</b></td>
                    <td className="num">{num(v.n, 0)}</td>
                    <td className="num">{pct(v.win_rate * 100, 0)}</td>
                    <td className="num">{rMult(v.avg_win)}</td>
                    <td className="num">{rMult(v.avg_loss)}</td>
                    <td className={`num ${tone(v.mean_r)}`}>{rMult(v.mean_r)}</td>
                    <td className="num">{fixed(v.t, 1)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Card>
      )}

      {cal.data && <StrategyRecord rows={cal.data.strategies} paperOnly={cal.data.paper_only_strategies} />}
      {cal.data && <ScalpConditions cond={cal.data.scalp_conditions} />}

      <div className="grid cols-2">
        <Card title="Predicted vs actual win rate" sub="The engine's win probability against what happened, by bucket" flush>
          {!cal.data ? <Loading /> : !(cal.data.reliability?.bins || []).length ? <Empty title="No measured buckets yet" /> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Predicted</th><th className="r">Average predicted</th><th className="r">Actual wins</th><th>Gap</th><th className="r">n</th></tr></thead>
                <tbody>
                  {(cal.data.reliability?.bins || []).map((b) => {
                    const gap = (b.actual - b.predicted) * 100;
                    return (
                      <tr key={b.lo}>
                        <td className="muted">{pct(b.lo * 100, 0)} to {pct(b.hi * 100, 0)}</td>
                        <td className="num">{pct(b.predicted * 100, 0)}</td>
                        <td className="num">{pct(b.actual * 100, 0)}</td>
                        <td style={{ width: 140 }} title={`${gap > 0 ? "+" : ""}${gap.toFixed(0)} points`}><div className="meter"><i style={{ width: `${Math.min(100, Math.abs(gap) * 2)}%`, background: Math.abs(gap) < 5 ? "var(--up)" : "var(--warn)" }} /></div></td>
                        <td className="num">{num(b.n, 0)}</td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          )}
        </Card>
        <Card title="Honest base rates" sub="Measured win rate of every signal, before any filtering" flush>
          {!cal.data ? <Loading /> : (
            <div className="table-wrap">
              <table className="table">
                <thead><tr><th>Symbol</th><th className="r">Sample</th><th className="r">Win rate</th><th className="r">Break-even</th><th className="r">PF</th><th className="r">Expectancy</th></tr></thead>
                <tbody>
                  {Object.values(cal.data.honest_base_rates).map((b) => (
                    <tr key={b.symbol}>
                      <td><b>{b.symbol}</b><div className="faint" style={{ fontSize: 11.5 }}>{b.style} · {b.window_days}d</div></td>
                      <td className="num">{num(b.sample_size, 0)}</td>
                      <td className={`num ${b.measured_winrate >= b.break_even_wr ? "up" : "down"}`}>{pct(b.measured_winrate, 1)}</td>
                      <td className="num">{pct(b.break_even_wr, 0)}</td>
                      <td className="num">{fixed(b.profit_factor, 2)}</td>
                      <td className={`num ${tone(b.expectancy_r)}`}>{rMult(b.expectancy_r)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </Card>
      </div>

      <Card title="Style reliability" sub="Backtested expectancy per trade style, used to weight AI consensus votes" flush>
        <ErrorNote error={rel.error} onRetry={rel.reload} />
        {!rel.data ? <Loading /> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Style</th><th className="r">Trades</th><th className="r">Win rate</th><th className="r">PF</th><th className="r">Expectancy</th><th className="r">Vote weight</th><th>Source</th></tr></thead>
              <tbody>
                {rel.data.styles.map((s) => (
                  <tr key={s.style}>
                    <td><b>{s.style.replace("_", " ").toLowerCase()}</b></td>
                    <td className="num">{num(s.trades, 0)}</td>
                    {s.trades ? <>
                      <td className="num">{pct(s.win_rate_pct, 1)}</td>
                      <td className="num">{fixed(s.profit_factor, 2)}</td>
                      <td className={`num ${tone(s.expectancy_r)}`}>{rMult(s.expectancy_r)}</td>
                    </> : <td className="r faint" colSpan={3}>not measured</td>}
                    <td className="num">{pct(s.weight * 100, 0)}</td>
                    <td className="faint">{s.source}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </>
  );
}
