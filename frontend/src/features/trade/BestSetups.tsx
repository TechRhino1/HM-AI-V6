import { useStore } from "../../state/store";
import { Badge, sideTone } from "../../components/ui";
import { setupRows } from "./chartModel";

const TONE = { Trading: "up", Needs: "warn", Waiting: "flat" } as const;

/** "Best setups now": the engine's three best across all symbols, each with one plain status. A click opens its chart. */
export function BestSetups() {
  const { telemetry, setSymbol, setTf } = useStore();
  const rows = setupRows(telemetry?.best_trades, telemetry?.radar_opportunities);
  return (
    <section aria-label="Best setups now">
      <div className="sec-title">Best setups now</div>
      {!rows.length ? <div className="faint" style={{ fontSize: 13 }}>{telemetry ? "No setups in the last scan." : "Loading…"}</div> : (
        <div className="setups">
          {rows.map((r) => (
            <button key={`${r.symbol}|${r.timeframe}|${r.side}`} type="button" className={`setup ${r.best ? "best" : ""}`}
              onClick={() => { setSymbol(r.symbol); setTf(r.timeframe); }}>
              <span className="row" style={{ gap: 8 }}><b>{r.symbol}</b><Badge tone={sideTone(r.side)}>{r.side}</Badge><span className="mono faint">{r.timeframe}</span></span>
              <span className="row" style={{ gap: 6 }}><Badge tone={TONE[r.state]}>{r.state === "Needs" ? "Too small" : r.state}</Badge><span className="muted">{r.note}</span></span>
            </button>
          ))}
        </div>
      )}
    </section>
  );
}
