import { useStore } from "../../state/store";
import { Badge } from "../../components/ui";
import { autopilotItems } from "./logic";
import type { AiStatus, StrategiesPayload } from "./types";

/** What the engine runs by itself, in one row above the four tabs; each chip opens the tab that controls it. */
export function AutopilotStrip({ strat, ai, tab, go }: { strat?: StrategiesPayload; ai?: AiStatus; tab: string; go: (r: string) => void }) {
  const { autoTune, telemetry } = useStore();
  return (
    <nav className="autopilot" aria-label="What runs automatically">
      {autopilotItems(strat, ai, autoTune, telemetry?.trade_style).map((i) => (
        <button key={i.label} type="button" className={`ap-chip ${tab === i.to ? "on" : ""}`} onClick={() => go(`system/${i.to}`)}>
          <span className="ap-label">{i.label}</span>
          <Badge tone={i.state === "Manual" ? "flat" : "accent"}>{i.state}</Badge>
          <span className="ap-text">{i.text}</span>
        </button>
      ))}
    </nav>
  );
}
