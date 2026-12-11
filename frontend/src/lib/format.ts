const nf = (min: number, max: number) => new Intl.NumberFormat(undefined, { minimumFractionDigits: min, maximumFractionDigits: max });

export const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);

export const money = (v: unknown, ccy = "USD") =>
  isNum(v) ? new Intl.NumberFormat(undefined, { style: "currency", currency: ccy || "USD", maximumFractionDigits: 2 }).format(v) : "—";

export const signedMoney = (v: unknown, ccy = "USD") => (isNum(v) ? (v > 0 ? "+" : "") + money(v, ccy) : "—");

export const num = (v: unknown, digits = 2) => (isNum(v) ? nf(0, digits).format(v) : "—");

export const fixed = (v: unknown, digits = 2) => (isNum(v) ? nf(digits, digits).format(v) : "—");

export const pct = (v: unknown, digits = 1) => (isNum(v) ? `${nf(0, digits).format(v)}%` : "—");

export const price = (v: unknown, digits?: number) => {
  if (!isNum(v)) return "—";
  const d = digits ?? (Math.abs(v) >= 1000 ? 2 : Math.abs(v) >= 10 ? 3 : 5);
  return v.toFixed(d);
};

export const rMult = (v: unknown) => (isNum(v) ? `${v > 0 ? "+" : ""}${v.toFixed(2)}R` : "—");

export const tone = (v: unknown): "up" | "down" | "flat" => (isNum(v) ? (v > 0 ? "up" : v < 0 ? "down" : "flat") : "flat");

/** Server timestamps are ISO, epoch seconds, or 'YYYY-MM-DD HH:MM:SS' (treated as UTC). */
export const parseTime = (v: unknown): Date | null => {
  if (typeof v === "number") return new Date(v < 1e12 ? v * 1000 : v);
  if (typeof v !== "string" || !v) return null;
  const s = /[zZ]$|[+-]\d\d:?\d\d$/.test(v) ? v : v.replace(" ", "T") + "Z";
  const d = new Date(s);
  return Number.isNaN(d.getTime()) ? null : d;
};

export const dateTime = (v: unknown) => {
  const d = parseTime(v);
  return d ? d.toLocaleString(undefined, { month: "short", day: "2-digit", hour: "2-digit", minute: "2-digit" }) : "—";
};

export const ago = (v: unknown) => {
  const d = parseTime(v);
  if (!d) return "—";
  const s = Math.max(0, (Date.now() - d.getTime()) / 1000);
  if (s < 60) return `${Math.round(s)}s ago`;
  if (s < 3600) return `${Math.round(s / 60)}m ago`;
  if (s < 86400) return `${Math.round(s / 3600)}h ago`;
  return `${Math.round(s / 86400)}d ago`;
};

export const duration = (seconds: unknown) => {
  if (!isNum(seconds)) return "—";
  const s = Math.max(0, Math.round(seconds));
  const d = Math.floor(s / 86400), h = Math.floor((s % 86400) / 3600), m = Math.floor((s % 3600) / 60);
  return d ? `${d}d ${h}h` : h ? `${h}h ${m}m` : `${m}m`;
};

/** Broker names carry suffixes (EURUSD#, GOLD.i#); show the canonical part. */
export const cleanSymbol = (s: unknown) => (typeof s === "string" ? s.replace(/[#.].*$/, "") : "");

// Why a trade closed, in words. Codes come from the engine (position_monitor, forward tests) or the broker deal.
const EXIT_REASONS: [RegExp, string, string][] = [
  [/^WEEKEND_FLATTEN/, "Weekend close", "Closed by the engine in the last 30 min before the market shut for the weekend, so it would not carry the weekend gap. Applies to manual trades in auto-pilot or trail mode too."],
  [/^WEEKEND_BANK/, "Weekend profit bank", "In profit near the weekend close, so the engine banked it instead of carrying the weekend gap."],
  [/^ROLLOVER_FLATTEN/, "Daily rollover close", "Closed before the 17:00 New York rollover so it would not pay overnight swap."],
  [/^NEWS_EVENT_BANK/, "News event", "Closed ahead of a high-impact news release."],
  [/^MARGIN_LADDER/, "Low margin", "Account margin level fell too low, so the engine closed the largest losing position."],
  [/^(PROXIMITY_TP_HARVEST|TP_ZONE_HARVEST)/, "Near target", "Price came close to the take-profit and stalled, so the engine took the profit."],
  [/^(STOP_LOSS|SL_HIT)/, "Stop loss", "Price hit the stop-loss at the broker."],
  [/^(TAKE_PROFIT|TP_HIT)/, "Take profit", "Price hit the take-profit at the broker."],
  [/^STOP_OUT/, "Broker stop-out", "The broker closed it because the account ran out of margin."],
  [/^TIME_STOP/, "Time limit", "Open too long without reaching its target, so the engine closed it."],
  [/STAGNATION/, "No progress", "The trade went nowhere for too long, so the engine closed it."],
  [/^REGIME_TIME_DECAY/, "Market changed", "The market regime changed and the trade ran out of time for it."],
  [/^STRUCTURAL_THESIS_INVALIDATION/, "Setup broken", "Market structure broke against the trade, so the reason to hold it was gone."],
  [/^STOP_AND_REVERSE/, "Reversed", "The engine closed it to take the opposite direction."],
  [/^ADVERSARIAL_ORDER_FLOW_SHIELD/, "Order-flow shield", "Order flow turned hard against the trade, so the engine cut it early."],
  [/^FT_/, "Forward-test exit", "A forward-test strategy closed it by its own pre-registered rule."],
  [/^UNFILLED/, "Never filled", "The pending order expired or was cancelled without filling."],
  [/^MANUAL/, "Closed by you", "Closed by hand in MT5 or the dashboard."],
  [/^(ENGINE|EXPERT)$/, "Closed by engine", "Closed by the engine; the specific rule was not recorded (older trade)."],
];

export const exitReason = (code: unknown): { label: string; why: string } => {
  const c = typeof code === "string" ? code.trim().toUpperCase() : "";
  if (!c) return { label: "—", why: "" };
  const hit = EXIT_REASONS.find(([re]) => re.test(c));
  const raw = code as string;
  return hit ? { label: hit[1], why: hit[2] } : { label: raw.replace(/_/g, " ").toLowerCase(), why: raw };
};
