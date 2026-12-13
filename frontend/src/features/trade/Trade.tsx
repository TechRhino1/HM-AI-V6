import { Watchlist } from "./Watchlist";
import { ChartPanel } from "./ChartPanel";
import { OrderTicket } from "./OrderTicket";
import { EngineView } from "./EngineView";
import { SignalPanel } from "./SignalPanel";
import { useStore } from "../../state/store";
import { usePoll } from "../../lib/hooks";
import { isNum } from "../../lib/format";
import type { Quote } from "./chartModel";

/** Trade desk: pick a symbol, read the chart and the engine's plan, place an order. */
export default function Trade({ go }: { sub: string; go: (r: string) => void }) {
  const { symbol } = useStore();
  // One request a second for the symbol on screen, shared by the chart and the ticket. Paused while the tab is hidden.
  const q = usePoll<Quote>(`/api/quote?symbol=${encodeURIComponent(symbol)}`, 1000);
  const quote = q.data && q.data.symbol === symbol && isNum(q.data.bid) && isNum(q.data.ask) ? q.data : undefined;
  return (
    <div className="trade-layout">
      <div className="watch"><Watchlist /></div>
      <div className="stack" style={{ gap: 18, minWidth: 0 }}>
        <ChartPanel quote={quote} />
        <details className="fold card">
          <summary>Engine details: plan, checks and risks</summary>
          <div className="trade-engine">
            <EngineView go={go} />
            <SignalPanel />
          </div>
        </details>
      </div>
      <OrderTicket quote={quote} />
    </div>
  );
}
