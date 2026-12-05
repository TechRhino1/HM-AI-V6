import { fixed, num, pct, rMult, tone } from "../../lib/format";
import { Badge, Card, Empty } from "../../components/ui";
import type { Parity } from "./useDeployment";

export interface RecordRow { n: number; mean_r: number; t: number; win_rate: number }
export interface StrategyRow extends RecordRow { style: string; strategy: string }
export interface CondRow extends RecordRow { label: string }
const words = (s: string) => s.replace(/_/g, " ").toLowerCase();
const cells = (v: RecordRow) => (
  <>
    <td className="num">{num(v.n, 0)}</td>
    <td className="num">{pct(v.win_rate * 100, 0)}</td>
    <td className={`num ${tone(v.mean_r)}`}>{rMult(v.mean_r)}</td>
    <td className="num">{fixed(v.t, 1)}</td>
  </>
);

/** Each strategy's measured record inside each style, and which strategies are held on paper. */
export function StrategyRecord({ rows, paperOnly }: { rows?: StrategyRow[]; paperOnly?: string[] }) {
  const held = new Set(paperOnly || []);
  return (
    <Card title="Measured result per strategy" sub="One trade at a time per symbol and style, scored on real prices, net of spread" flush>
      {held.size > 0 && (
        <div className="row wrap" style={{ gap: 6, padding: "10px 14px" }}>
          <span className="faint small">Recorded on paper, no real orders:</span>
          {[...held].map((s) => <Badge key={s} tone="warn">Paper Â· {words(s)}</Badge>)}
        </div>
      )}
      {!rows?.length ? <Empty title="No scored setups per strategy yet">The daily calibration job fills this table on its next run.</Empty> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Style</th><th>Strategy</th><th>Orders</th><th className="r">Trades</th><th className="r">Win rate</th><th className="r">Average result</th><th className="r">t</th></tr></thead>
            <tbody>
              {rows.map((r) => (
                <tr key={`${r.style}|${r.strategy}`}>
                  <td className="muted">{words(r.style)}</td>
                  <td><b>{words(r.strategy)}</b></td>
                  <td>{held.has(r.strategy) ? <Badge tone="warn">Paper</Badge> : <span className="faint">by style</span>}</td>
                  {cells(r)}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

const SECTIONS: [string, string][] = [["session", "Session (UTC)"], ["regime", "Market regime"], ["strategy", "Strategy"], ["news", "After a high-impact release"]];

/** Scalp's paper record split by the condition it was taken in. A Scalp cell earns real orders per symbol and session. */
export function ScalpConditions({ cond }: { cond?: Record<string, CondRow[]> }) {
  const any = SECTIONS.some(([k]) => cond?.[k]?.length);
  return (
    <Card title="Scalp by market condition" sub="Paper record. Asia 21:00 to 06:59, London 07:00 to 11:59, New York 12:00 to 20:59" flush>
      {!any ? <Empty title="No scored Scalp setups yet">Scalp is on paper; its record by session, regime and news shows after the daily job has scored some.</Empty> : (
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Condition</th><th className="r">Trades</th><th className="r">Win rate</th><th className="r">Average result</th><th className="r">t</th></tr></thead>
            {SECTIONS.filter(([k]) => cond?.[k]?.length).map(([k, title]) => (
              <tbody key={k}>
                <tr><th colSpan={5} scope="rowgroup" className="muted">{title}</th></tr>
                {cond![k].map((r) => <tr key={r.label}><td><b>{words(r.label)}</b></td>{cells(r)}</tr>)}
              </tbody>
            ))}
          </table>
        </div>
      )}
    </Card>
  );
}

const top = (mix: Record<string, number>) => Object.entries(mix).sort((a, b) => b[1] - a[1]).slice(0, 3)
  .map(([k, v]) => `${words(k)} ${v}`).join(", ") || "none";

/** Whether the weekly replay behind the deployment gate takes the trades the live engine sends. */
export function ParityNote({ parity }: { parity?: Parity | null }) {
  if (!parity || parity.match_pct == null) {
    return <div className="faint small" style={{ padding: "10px 14px" }}>Replay matches live: not measured yet{parity?.status && parity.status !== "OK" ? ` (${words(parity.status)})` : ""}.</div>;
  }
  const low = parity.match_pct < 50;
  return (
    <details className="fold" style={{ padding: "10px 14px" }}>
      <summary>
        <Badge tone={low ? "down" : "up"} dot>Replay matches live: {pct(parity.match_pct, 0)}</Badge>{" "}
        <span className="faint small">{parity.matched} of {parity.live} live would-send setups were also taken by the replay, {parity.window}</span>
      </summary>
      {low && <div className="alert down" style={{ margin: "8px 0" }}>The gate above is decided on replay trades that are mostly not the trades the live engine sends.</div>}
      <div className="table-wrap">
        <table className="table">
          <thead><tr><th>Style</th><th className="r">Live setups</th><th className="r">Also in replay</th><th className="r">Replay trades</th><th>Live strategies</th><th>Replay strategies</th></tr></thead>
          <tbody>
            {Object.entries(parity.by_style || {}).map(([style, v]) => (
              <tr key={style}>
                <td><b>{words(style)}</b></td>
                <td className="num">{num(v.live, 0)}</td>
                <td className="num">{v.match_pct == null ? "—" : `${num(v.matched, 0)} (${pct(v.match_pct, 0)})`}</td>
                <td className="num">{num(v.replay, 0)}</td>
                <td className="muted" style={{ whiteSpace: "normal" }}>{top(v.live_mix.strategies)}</td>
                <td className="muted" style={{ whiteSpace: "normal" }}>{top(v.replay_mix.strategies)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </details>
  );
}
