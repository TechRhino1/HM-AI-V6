import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { DispatchNotice } from "./SymbolUniverse";

const route = (module: string, real: boolean) => ({ module, market: "gold", mode: real ? "real" : "auto", real,
  why: real ? "" : "Auto mode sends no real orders" });

describe("DispatchNotice", () => {
  it("says no symbol can trade when every strategy is shadow-only", () => {
    const html = renderToStaticMarkup(<DispatchNotice routes={[route("gold_asia", false)]} />);
    expect(html).toContain("alert down");
    expect(html).toContain("The main engine is off (shadow only).");
    expect(html).toContain("No real orders on any symbol right now");
    expect(html).toContain("(gold_asia: Auto mode sends no real orders");
  });
  it("names the strategies that do send real orders", () => {
    const html = renderToStaticMarkup(<DispatchNotice routes={[route("gold_asia", true), route("index_ibs", false)]} />);
    expect(html).toContain("alert warn");
    expect(html).toContain("Real orders come from the strategies: gold_asia (gold).");
  });
});
