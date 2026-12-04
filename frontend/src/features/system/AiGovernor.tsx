import { api } from "../../lib/api";
import type { Resource } from "../../lib/hooks";
import { ago, fixed } from "../../lib/format";
import { useFeedback } from "../../components/feedback";
import { Badge, Card, Empty, ErrorNote, Loading, Stat, Switch } from "../../components/ui";
import { Sparkline } from "../../components/viz";
import { feedLine } from "./logic";
import type { AiStatus, FeedRow, Governor, ModelHealth } from "./types";

const MODEL_STATE: Record<ModelHealth["state"], { tone: "up" | "warn" | "down" | "flat"; label: string }> = {
  ok: { tone: "up", label: "ok" },
  busy: { tone: "warn", label: "busy at Google" },
  quota: { tone: "down", label: "daily free cap reached" },
  retired: { tone: "flat", label: "retired" },
};
const clock = (epochS?: number | null) => (epochS ? new Date(epochS * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "—");
const isAi = (source?: string | null) => source === "LLM";
const SYM: Record<string, { tone: "up" | "warn" | "down"; word: string }> = {
  ENABLED: { tone: "up", word: "enabled" }, THROTTLED: { tone: "warn", word: "caution" }, PAUSED: { tone: "down", word: "paused" },
};

/** One chip per symbol the governor ruled on: enabled, caution (throttled) or paused, with its reason on hover. */
export function SymbolChips({ g }: { g: Governor }) {
  // An engine not yet restarted sends only the two lists; the chips then show those.
  const syms: NonNullable<Governor["symbols"]> = g.symbols ?? Object.fromEntries([...g.paused.map((s) => [s, { status: "PAUSED" }]), ...g.throttled.map((s) => [s, { status: "THROTTLED" }])]);
  const rows = Object.entries(syms).sort(([a], [b]) => a.localeCompare(b));
  if (!rows.length) return <div className="faint small">No symbol is paused or under caution.</div>;
  return (
    <div className="row wrap" role="list" aria-label="Governor status per symbol">
      {rows.map(([s, d]) => {
        const k = SYM[String(d.status)] ?? SYM.ENABLED;
        return <span key={s} role="listitem" className="chip static" title={d.reason || k.word}><span className={`dot ${k.tone}`} />{s}<span className="faint">{k.word}</span></span>;
      })}
    </div>
  );
}

/** Everything the automation changed, newest first, each as one plain sentence. */
export function Feed({ rows }: { rows: FeedRow[] }) {
  if (!rows.length) return <Empty title="Nothing recorded yet" />;
  return (
    <div className="list">
      {rows.map((r, i) => {
        const f = feedLine(r);
        return (
          <div key={`${r.ts}-${i}`} className="list-item feed-row">
            <span className="faint small feed-when" title={r.ts}>{ago(r.ts)}</span>
            <Badge tone={f.tone}>{f.kind}</Badge>
            <span className="grow small">{f.text}</span>
          </div>
        );
      })}
    </div>
  );
}

/** The risk governor: what it has set now, each symbol's status, and one feed of everything the automation did.
 *  The governor can only cut risk; an AI "pause" is shown as caution, only the rule-based governor pauses. */
export function AiGovernor({ st }: { st: Resource<AiStatus> }) {
  const { run } = useFeedback();
  const g = st.data?.governor;
  const ai = g?.ai;
  const backoff = ai?.backoff_until ? new Date(ai.backoff_until).getTime() > Date.now() : false;
  const health = !ai?.enabled ? { tone: "flat" as const, text: "AI off (rule-based)" }
    : backoff ? { tone: "warn" as const, text: "AI backing off" }
    : isAi(g?.source) ? { tone: "up" as const, text: "AI active" }
    : { tone: "accent" as const, text: "rule-based until next AI read" };
  const hist = (g?.risk_history || []).map((h) => h.risk_multiplier).filter((v): v is number => v != null);
  const throttle = st.data?.throttle_mult;
  const cutOn = throttle != null && throttle < 1;
  const models = st.data?.models || [];

  const setCut = (on: boolean) => run(() => api.post("/api/action/set_governor_throttle", { on }), {
    success: on ? "Cautioned symbols now trade at half risk" : "Caution is advice only again",
    confirm: on ? { title: "Cut risk on cautioned symbols?", danger: true, confirmLabel: "Cut risk",
      body: "The main engine will halve its risk target on any symbol the governor marks caution. This account trades the smallest lot, so most of those trades will be refused, not made smaller. In the recorded history about 3 symbols were under caution at a time, gold and silver in about 4 of every 10 readings (off-hours). Strategy modules such as Gold Asia are not affected." }
      : undefined,
  }).then(st.reload);

  return (
    <>
      <Card title="Risk governor"
        sub={st.data?.provider ? `${st.data.provider} · ${st.data.model || "default model"} · it can lower risk, never raise it` : "No AI key configured: the governor runs on its rules"}
        actions={g && <Badge tone={health.tone} dot>{health.text}</Badge>}>
        <ErrorNote error={st.error} onRetry={st.reload} />
        {st.loading && !st.data ? <Loading /> : !g ? <Empty title="Governor state unavailable" /> : (
          <div className="stack" style={{ gap: 14 }}>
            <div className="grid cols-4">
              <Stat label="Risk per trade" value={g.risk_multiplier != null ? `${fixed(g.risk_multiplier, 2)}×` : "—"}
                tone={g.risk_multiplier != null && g.risk_multiplier < 1 ? "warn" : undefined} hint={(g.risk_posture || "").toLowerCase() || undefined}>
                <Sparkline values={hist} height={26} label={`Risk multiplier over its last ${hist.length} changes`} />
              </Stat>
              <Stat label="Decided by" value={isAi(g.source) ? "AI" : "Rules"} hint={g.updated_at ? `updated ${ago(g.updated_at)}` : undefined} />
              <Stat label="AI calls" value={`${ai?.calls ?? 0}`} hint={`${ai?.failures ?? 0} failed${ai?.last_latency_ms ? ` · last ${(ai.last_latency_ms / 1000).toFixed(1)}s` : ""}`}
                tone={ai?.failures ? "warn" : undefined} />
              <Stat label="Last AI answer" value={ai?.last_ok_at ? ago(ai.last_ok_at) : "never"}
                hint={backoff && ai?.backoff_until ? `retry after ${new Date(ai.backoff_until).toLocaleTimeString()}` : undefined} />
            </div>
            {g.reasoning && <p className="muted small">{g.reasoning}</p>}
            <SymbolChips g={g} />
            <label className="row between wrap setting-row">
              <span className="grow">
                <b>Cut risk on cautioned symbols</b>
                <div className="faint small">{throttle == null ? "Available after the next engine restart."
                  : cutOn ? `On: a symbol under caution trades at ${fixed(throttle, 2)}× the governor's risk.`
                  : "Off: caution is advice only and changes nothing."}</div>
              </span>
              <Switch checked={cutOn} disabled={throttle == null} onChange={setCut} label="Cut risk on cautioned symbols" />
            </label>
            {ai?.last_error && <p className="faint small">Last AI error {ai.last_error_at ? ago(ai.last_error_at) : ""}: {ai.last_error}</p>}
          </div>
        )}
      </Card>

      <Card title="What the automation did" sub="Risk changes, Auto moves, mode changes, resets and saved settings, newest first" flush>
        <Feed rows={g?.feed ?? g?.activity ?? []} />
      </Card>

      <details className="fold card">
        <summary>AI models ({models.filter((m) => m.state === "ok").length} of {models.length} usable now)</summary>
        <p className="faint small" style={{ padding: "0 16px" }}>All free tier. A model that is busy or has spent its daily allowance is skipped until it recovers.</p>
        {!models.length ? <Empty title="No model called yet in this engine session" /> : (
          <div className="table-wrap">
            <table className="table">
              <thead><tr><th>Model</th><th>State</th><th>Usable again</th><th>Last answer</th></tr></thead>
              <tbody>
                {models.map((m) => (
                  <tr key={m.model}>
                    <td><b>{m.model}</b></td>
                    <td><Badge tone={MODEL_STATE[m.state]?.tone ?? "flat"} dot>{MODEL_STATE[m.state]?.label ?? m.state}</Badge></td>
                    <td className="muted">{m.state === "ok" ? "now" : clock(m.until)}</td>
                    <td className="muted">{m.last_ok_at ? ago(new Date(m.last_ok_at * 1000).toISOString()) : "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </details>
    </>
  );
}
