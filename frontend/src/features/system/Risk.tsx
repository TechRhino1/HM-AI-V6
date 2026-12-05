import { useStore } from "../../state/store";
import { fixed, money } from "../../lib/format";
import { Badge, Card, Empty, KV, Meter } from "../../components/ui";
import type { RiskLimit, RiskStatus } from "../../lib/types";

const STATE = {
  ok: { tone: "up", meter: "good", text: "Inside" }, near: { tone: "warn", meter: "warn", text: "Close" },
  over: { tone: "down", meter: "danger", text: "At limit" },
} as const;
const show = (v: number, unit: RiskLimit["unit"]) => (unit === "count" ? fixed(v, 0) : `${fixed(v, 2)}%`);
const times = (v: number) => `${fixed(v, 2)}×`;

/** Every risk limit against its use now, the size reductions in force, and the breaker. */
export function RiskView({ risk }: { risk?: RiskStatus }) {
  if (!risk?.limits) {
    return (
      <Card title="Risk limits">
        <Empty title="No risk data yet">The limits show once the broker account is synced. An engine started before this page was added needs a restart.</Empty>
      </Card>
    );
  }
  const s = risk.sizing;
  const over = risk.limits.filter((l) => l.state === "over").length;
  return (
    <>
      <Card title="Risk limits" sub="Each limit against its use now" flush
        actions={<Badge tone={over ? "down" : "up"} dot>{over ? `${over} at limit` : "All inside"}</Badge>}>
        <div className="table-wrap">
          <table className="table">
            <thead><tr><th>Limit</th><th className="r">Now</th><th className="r">Limit</th><th>Use</th><th>State</th></tr></thead>
            <tbody>
              {risk.limits.map((l) => (
                <tr key={l.name}>
                  <td style={{ whiteSpace: "normal" }}><b>{l.name}</b>{l.note && <div className="faint" style={{ fontSize: 12 }}>{l.note}</div>}</td>
                  <td className="num">{show(l.value, l.unit)}</td>
                  <td className="num">{show(l.limit, l.unit)}</td>
                  <td style={{ minWidth: 120 }}><Meter value={l.value} max={l.limit} tone={STATE[l.state].meter} /></td>
                  <td><Badge tone={STATE[l.state].tone}>{STATE[l.state].text}</Badge></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </Card>
      <div className="grid cols-2">
        {s && (
          <Card title="Order size now" sub="Reductions multiply; at the minimum lot they shrink the allowance">
            <KV items={[
              ["Size multiplier", <b className="mono">{times(s.combined)}</b>],
              ["From drawdown", times(s.drawdown)],
              ["From today's loss", times(s.daily)],
              ["From losses in a row", times(s.streak)],
              ["From portfolio heat", times(s.heat)],
              ["Risk per order", `${fixed(s.per_trade_risk_pct, 2)}%`],
              ["Minimum-lot allowance now", `${fixed(s.min_lot_allowance_pct, 2)}%`],
              [s.lookback_days ? `Below the ${s.lookback_days}-day peak` : "Below the peak", `${fixed(s.rolling_drawdown_pct, 2)}% (peak ${money(s.rolling_peak)})`],
            ]} />
          </Card>
        )}
        <Card title="Trading halts">
          <KV items={[
            ["Circuit breaker", risk.circuit_breaker_active ? <Badge tone="down" dot>Halted</Badge> : <Badge tone="up" dot>Clear</Badge>],
            ...(risk.circuit_breaker_active ? [["Reason", risk.circuit_breaker_reason || "not given"] as [string, string]] : []),
            ["New risk", risk.allow_new_risk ? "Allowed" : "Blocked by portfolio heat"],
            ["Paused symbols", risk.paused_symbols?.length ? risk.paused_symbols.join(", ") : "None"],
            ["Day started at", money(risk.daily_start_equity)],
            ["All-time peak", money(risk.peak_equity)],
          ]} />
        </Card>
      </div>
    </>
  );
}

export function Risk() {
  const { risk } = useStore();
  return <RiskView risk={risk} />;
}
