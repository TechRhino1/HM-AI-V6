import { Seg } from "../../components/ui";
import { usePoll } from "../../lib/hooks";
import { Controls } from "./Controls";
import { Strategies } from "./Strategies";
import { SymbolUniverse } from "./SymbolUniverse";
import { Users } from "./Users";
import { AccountSettings } from "./AccountSettings";
import { AiGovernor } from "./AiGovernor";
import { Health } from "./Health";
import { Risk } from "./Risk";
import { AutopilotStrip } from "./AutopilotStrip";
import type { AiStatus, StrategiesPayload } from "./types";

const TABS = [
  { value: "controls", label: "Engine controls" },
  { value: "risk", label: "Risk" },
  { value: "strategies", label: "Strategies" },
  { value: "health", label: "Health" },
  { value: "ai", label: "AI governor" },
  { value: "symbols", label: "Symbol universe" },
  { value: "users", label: "Users" },
  { value: "account", label: "My account" },
];
const AUTOMATION = ["strategies", "health", "ai", "symbols"];

/** System: how the engine runs (mode, style, safety), what it trades, and who can use the console. */
export default function System({ sub, go }: { sub: string; go: (r: string) => void }) {
  const tab = TABS.some((t) => t.value === sub) ? sub : "controls";
  const auto = AUTOMATION.includes(tab);
  // Polled here once: the strip and the tab below read the same answer.
  const strat = usePoll<StrategiesPayload>(auto ? "/api/strategies" : null, 15000);
  const ai = usePoll<AiStatus>(auto ? "/api/ai/status" : null, 30000);
  return (
    <>
      <Seg value={tab} onChange={(v) => go(`system/${v}`)} options={TABS} />
      {auto && <AutopilotStrip strat={strat.data} ai={ai.data} tab={tab} go={go} />}
      {tab === "controls" && <Controls />}
      {tab === "risk" && <Risk />}
      {tab === "strategies" && <Strategies res={strat} />}
      {tab === "health" && <Health />}
      {tab === "ai" && <AiGovernor st={ai} />}
      {tab === "symbols" && <SymbolUniverse />}
      {tab === "users" && <Users />}
      {tab === "account" && <AccountSettings />}
    </>
  );
}
