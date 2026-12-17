import { api } from "../../lib/api";
import type { Resource } from "../../lib/hooks";
import { useFeedback } from "../../components/feedback";
import { Badge, Card, ErrorNote, Loading, Switch } from "../../components/ui";
import type { FeatureRow, FeaturesPayload } from "./types";

const GROUPS: { id: FeatureRow["group"]; title: string; sub: string }[] = [
  { id: "entries", title: "Extra trades", sub: "Each one lets the engine take trades it would otherwise refuse. None has passed its test." },
  { id: "safety", title: "Safety checks", sub: "These only block orders or close trades early. Keep them on." },
  { id: "exits", title: "Extra exits", sub: "Other ways to close a trade. Off means the engine only records what it would have done." },
];

/** The features as three lists, each with its state and an on/off switch. */
export function FeaturesView({ rows, onSet }: { rows: FeatureRow[]; onSet: (f: FeatureRow, on: boolean) => void }) {
  return (
    <div className="grid cols-2" style={{ alignItems: "start" }}>
      {GROUPS.map((g) => {
        const list = rows.filter((f) => f.group === g.id);
        const off = list.filter((f) => !f.on).length;
        return (
          <Card key={g.id} title={g.title} sub={g.sub} flush
            actions={<Badge tone={off ? "flat" : "up"}>{off ? `${off} off` : "All on"}</Badge>}>
            <div className="list">
              {list.map((f) => (
                <div key={f.key} className="list-item">
                  <span className="grow"><b>{f.label}</b><div className="faint small">{f.note}</div>
                    {f.restart_needed && <div className="small">Saved. It takes effect when the engine restarts.</div>}</span>
                  <Badge tone={f.on ? "up" : "flat"} dot>{f.on ? "On" : "Off"}</Badge>
                  <Switch checked={f.on} onChange={(on) => onSet(f, on)} label={f.label} />
                </div>
              ))}
            </div>
          </Card>
        );
      })}
    </div>
  );
}

/** System › Features: what is switched off in the engine, and the button to turn it on. */
export function Features({ res }: { res: Resource<FeaturesPayload> }) {
  const { run } = useFeedback();
  if (!res.data) return res.error ? <ErrorNote error={res.error} onRetry={res.reload} /> : <Loading rows={6} />;
  const set = (f: FeatureRow, on: boolean) => {
    const ask = on ? f.confirm : f.group === "safety";
    return run(() => api.post("/api/action/set_feature", { key: f.key, on, confirm: ask }), {
      success: `${f.label}: ${on ? "on" : "off"}`,
      confirm: ask ? { title: `Turn ${on ? "on" : "off"} "${f.label}"?`, danger: true, confirmLabel: on ? "Turn on" : "Turn off", body: f.note } : undefined,
    }).then(res.reload);
  };
  return <FeaturesView rows={res.data.features} onSet={set} />;
}
