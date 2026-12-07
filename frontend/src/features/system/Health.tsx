import { useState } from "react";
import { api } from "../../lib/api";
import { usePoll } from "../../lib/hooks";
import { ago, fixed } from "../../lib/format";
import { Badge, Card, Empty, ErrorNote, KV, Loading, Meter } from "../../components/ui";
import { useFeedback } from "../../components/feedback";
import { Gauge, HEALTH_TONE, levelOf, StatusStrip } from "../../components/viz";
import type { Health as Level, Pass } from "../../components/viz";
import { CHECK_LABEL, countByStatus, groupChecks } from "./logic";
import type { Check, MonitorResp, VerifierRow } from "./types";

interface SystemAlert { id: string; title: string; message: string; severity: string; source: string; timestamp: number; acknowledged?: boolean }
const SEV_TONE: Record<string, "up" | "warn" | "down" | "flat"> = { INFO: "up", WARNING: "warn", CRITICAL: "down", FATAL: "down" };
const OUTCOME_TONE: Record<string, "up" | "warn" | "down" | "flat"> = {
  APPROVED: "up", REJECTED: "warn", NEEDS_ANALYSIS: "flat", BLOCKED_RISK: "down",
};
const WORD: Record<Level, string> = { OK: "ok", WARN: "warning", CRITICAL: "critical" };
const P95_LABEL: Record<string, string> = { decision: "Decision", order: "Order send", rates_fetch: "Price bars", http: "Dashboard" };

/** One check as a tile: name, status in words, the measured value, the detail, and its last two hours. */
export function CheckTile({ name, c, history }: { name: string; c: Check; history?: Pass[] }) {
  const label = CHECK_LABEL[name] || name.replace(/_/g, " ");
  return (
    <div className={`tile ${c.status === "OK" ? "" : HEALTH_TONE[c.status]}`}>
      <div className="row between">
        <b className="small">{label}</b>
        <Badge tone={HEALTH_TONE[c.status]} dot>{c.escalated ? "persistent " : ""}{WORD[c.status] ?? String(c.status).toLowerCase()}</Badge>
      </div>
      {!!c.value && name !== "broker_account" && <div className="mono tile-val">{Number.isInteger(c.value) ? c.value : fixed(c.value, 2)}</div>}
      <div className="muted small">{c.detail}</div>
      <StatusStrip quiet history={history} name={name} label={`${label}, last two hours`} />
    </div>
  );
}

/** CPU and memory dials and the slowest-5% response times against their limits. */
export function Machine({ resources, latency }: { resources?: Check; latency?: Check }) {
  const dials = [["CPU", resources?.cpu_pct], ["Memory", resources?.mem_pct]] as const;
  const limits = (latency?.threshold || {}) as Record<string, number>;
  const p95 = Object.entries(latency?.p95 || {}).filter(([, v]) => v != null) as [string, number][];
  const hasDials = dials.some(([, v]) => v != null);
  if (!hasDials && !p95.length) return null;
  return (
    <div className={hasDials && p95.length ? "grid cols-2" : undefined}>
      {hasDials && <div className="gauges">
        {dials.map(([label, v]) => v != null && (
          <div key={label} className="gauge-cell">
            <Gauge value={v} max={100} display={`${Math.round(v)}%`} label={label} />
            <span className="muted">{label}</span>
          </div>
        ))}
        {resources?.disk_free_gb != null && <div className="gauge-cell"><b className="mono">{fixed(resources.disk_free_gb, 0)} GB</b><span className="muted">Disk free</span></div>}
      </div>}
      {p95.length > 0 && <div className="stack tight">
        <div className="muted small">Slowest 5% of responses, against each limit</div>
        {p95.map(([k, v]) => (
          <div key={k} className="meter-row">
            <span>{P95_LABEL[k] || k}</span>
            <Meter value={v} max={limits[k] || v || 1} tone={limits[k] ? levelOf(v, limits[k]) : undefined} />
            <span className="mono">{fixed(v, 2)} s{limits[k] ? ` / ${fixed(limits[k], 0)} s` : ""}</span>
          </div>
        ))}
      </div>}
    </div>
  );
}

/** Monitor and self-heal alerts, newest first, kept across restarts (data/alerts). */
function SystemAlerts() {
  const res = usePoll<{ alerts: SystemAlert[] }>("/api/alerts?limit=100", 15000);
  const { toast } = useFeedback();
  const [acked, setAcked] = useState<Set<string>>(new Set());
  const [all, setAll] = useState(false);
  const rows = (res.data?.alerts || []).map((a) => ({ ...a, acknowledged: a.acknowledged || acked.has(a.id) }));
  const open = rows.filter((a) => !a.acknowledged && a.severity !== "INFO");
  const shown = all ? rows : open;
  const ack = async (ids: string[]) => {
    try {
      await api.post("/api/system-alerts/ack", { ids });
      setAcked((s) => new Set([...s, ...ids]));
    } catch (e: any) {
      toast("down", "Could not acknowledge alert(s)", e?.message || "Request failed");
    }
  };
  return (
    <Card title="Alerts" sub={`${open.length} to acknowledge · recoveries show as info · history survives restarts`}
      actions={<>
        <button className={`chip ${all ? "on" : ""}`} onClick={() => setAll(!all)}>{all ? "Showing all" : `Show all (${rows.length})`}</button>
        <button className="btn sm" disabled={!open.length} onClick={() => ack(open.map((a) => a.id))}>Acknowledge all</button>
      </>}>
      <ErrorNote error={res.error} onRetry={res.reload} />
      {!shown.length ? <Empty title={rows.length ? "Nothing to acknowledge" : "No system alerts"} /> : (
        <div className="stack">
          {shown.map((a) => (
            <div key={a.id} className={`alert-item ${a.acknowledged ? "acked" : ""} ${SEV_TONE[a.severity] || ""}`}>
              <div className="row wrap">
                <Badge tone={SEV_TONE[a.severity] || "flat"}>{a.severity.toLowerCase()}</Badge>
                <b className="grow">{a.title}</b>
                <span className="faint small">{ago(a.timestamp)}</span>
                {!a.acknowledged && a.severity !== "INFO" && <button className="btn ghost sm" onClick={() => ack([a.id])}>Ack</button>}
              </div>
              <div className="muted small">{a.message}</div>
            </div>
          ))}
        </div>
      )}
    </Card>
  );
}

/** System health: the watchdog's checks as status tiles with their history, alerts, and the raw logs folded away. */
export function Health() {
  const mon = usePoll<MonitorResp>("/api/monitor", 15000);
  const ver = usePoll<{ mode: string; rows: VerifierRow[] }>("/api/verifier/recent?limit=25", 15000);
  const m = mon.data?.monitor;
  const checks = m?.checks || {};
  const n = countByStatus(checks);
  const total = n.OK + n.WARN + n.CRITICAL;
  const history = mon.data?.history;

  return (
    <>
      <Card title="System health" sub={m?.checked_at ? `checked ${ago(m.checked_at)} · the watchdog re-checks every minute` : "waiting for the first watchdog pass"}
        actions={m?.status && <Badge tone={HEALTH_TONE[m.status]} dot>{WORD[m.status]}</Badge>}>
        <ErrorNote error={mon.error} onRetry={mon.reload} />
        {mon.loading && !mon.data ? <Loading /> : !total ? <Empty title="No monitor result yet" /> : (
          <div className="stack" style={{ gap: 16 }}>
            <div className="stack tight">
              <div className="sbar" role="img" aria-label={`${n.OK} checks ok, ${n.WARN} warning, ${n.CRITICAL} critical`}>
                {(["CRITICAL", "WARN", "OK"] as Level[]).map((s) => n[s] > 0 && <i key={s} className={HEALTH_TONE[s]} style={{ flexGrow: n[s] }} />)}
              </div>
              <div className="row wrap small">
                <span><b className="mono">{n.OK}</b> ok</span>
                <span><b className="mono">{n.WARN}</b> warning</span>
                <span><b className="mono">{n.CRITICAL}</b> critical</span>
                <span className="faint">of {total} checks</span>
              </div>
              {m?.status === "CRITICAL" && !n.CRITICAL && <div className="small" style={{ color: "var(--down)" }}>Overall critical: a warning has lasted past the watchdog's escalation time (marked persistent below).</div>}
            </div>
            <div className="stack tight">
              <div className="muted small">Overall status, last two hours (one cell a minute)</div>
              <StatusStrip history={history} label="Overall status, last two hours" />
            </div>
            <Machine resources={checks.resources} latency={checks.latency} />
          </div>
        )}
      </Card>

      {groupChecks(checks).map(({ group, rows }) => (
        <Card key={group} title={group} sub={`${rows.filter(([, c]) => c.status !== "OK").length || "no"} problem${rows.filter(([, c]) => c.status !== "OK").length === 1 ? "" : "s"} · ${rows.length} checks`}>
          <div className="tile-grid">
            {rows.map(([name, c]) => <CheckTile key={name} name={name} c={c} history={history} />)}
          </div>
        </Card>
      ))}

      <SystemAlerts />

      <details className="fold card">
        <summary>Activity log (order checks, trade management, advisory, switches)</summary>
        <div className="stack" style={{ gap: 18, padding: 16 }}>
          <section>
            <h3>Pre-send verifier <span className="faint small">mode: {ver.data?.mode || "—"} · shadow records verdicts without blocking</span></h3>
            <ErrorNote error={ver.error} onRetry={ver.reload} />
            {!ver.data?.rows?.length ? <Empty title="No orders verified yet" /> : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>When</th><th>Order</th><th>Origin</th><th>Verdict</th><th>Failed rules</th><th className="r">ms</th></tr></thead>
                  <tbody>
                    {ver.data.rows.map((r, i) => (
                      <tr key={i}>
                        <td>{ago(r.ts)}</td>
                        <td>{r.symbol} {r.side}</td>
                        <td>{r.origin}</td>
                        <td><Badge tone={OUTCOME_TONE[r.outcome] || "flat"}>{r.outcome.toLowerCase().replace("_", " ")}</Badge></td>
                        <td className="wrap-cell">{r.reasons.filter((x) => !x.ok).map((x) => `${x.rule}: ${x.detail ?? ""}`).join("; ") || "—"}</td>
                        <td className="num">{fixed(r.ms, 1)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section>
            <h3>Position monitor actions <span className="faint small">every stop or target change and close on open trades</span></h3>
            {!mon.data?.monitor_actions?.length ? <Empty title="No monitor actions yet" /> : (
              <div className="table-wrap">
                <table className="table">
                  <thead><tr><th>When</th><th>Position</th><th>Rule</th><th>Action</th><th>Status</th><th>Detail</th></tr></thead>
                  <tbody>
                    {mon.data.monitor_actions.map((a, i) => (
                      <tr key={i}>
                        <td>{ago(a.ts)}</td>
                        <td>#{a.ticket} {a.symbol} {a.side}</td>
                        <td>{a.rule}</td>
                        <td>{a.action}</td>
                        <td><Badge tone={a.status === "SHADOW" ? "warn" : a.status === "MODIFIED" || a.status === "ENFORCE" ? "up" : "flat"}>{String(a.status || "").toLowerCase()}</Badge></td>
                        <td className="wrap-cell">{a.new_sl != null ? `SL ${a.old_sl ?? "—"} → ${a.new_sl}` : a.detail || ""}{a.reason ? ` (${a.reason})` : ""}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </section>

          <section>
            <h3>AI operations advisory <span className="faint small">hourly · recommendations only, nothing here changes trading</span></h3>
            {!mon.data?.advisory?.recommendations?.length ? <Empty title="No advisory yet" /> : (
              <ul className="small">
                {mon.data.advisory.recommendations.map((r, i) => (
                  <li key={i}><Badge tone={r.priority === "HIGH" ? "down" : r.priority === "MEDIUM" ? "warn" : "flat"}>{r.priority.toLowerCase()}</Badge>{" "}
                    <b>{r.area}:</b> {r.finding} — {r.recommendation}</li>
                ))}
              </ul>
            )}
          </section>

          {mon.data?.config && (
            <section>
              <h3>Safety switches <span className="faint small">read from config/settings.json</span></h3>
              <KV items={[
                ["Verifier mode", String(mon.data.config.verifier.mode)],
                ["Verifier budget", `${mon.data.config.verifier.budget_ms} ms`],
                ["R:R single-source floor", String(mon.data.config.gates.rr_floor_mode)],
                ["Promotion-hole fix", String(mon.data.config.gates.promotion_hole_mode)],
                ["Elite bypass", mon.data.config.gates.elite_bypass_enabled ? "enabled" : "disabled"],
                ["Forward tests gated", mon.data.config.forward_tests.gated ? "yes" : "no"],
              ]} />
            </section>
          )}
        </div>
      </details>
    </>
  );
}
