import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { DispatchNotice } from "./SymbolUniverse";

const route = (module: string, real: boolean) => ({ module, market: "gold", mode: real ? "real" : "auto", real,
  why: real ? "" : "auto: the allocator failed its walk-forward validation (shadow only)" });

describe("DispatchNotice", () => {
  it("says no symbol can trade when every strategy is shadow-only", () => {
    const html = renderToStaticMarkup(<DispatchNotice routes={[route("gold_asia", false)]} />);
    expect(html).toContain("alert down");
    expect(html).toContain("No real orders on any symbol right now");
    expect(html).toContain("(gold_asia: auto: the allocator failed");
  });
  it("names the strategies that do send real orders", () => {
    const html = renderToStaticMarkup(<DispatchNotice routes={[route("gold_asia", true), route("index_ibs", false)]} />);
    expect(html).toContain("alert warn");
    expect(html).toContain("Real orders come from the strategies: gold_asia (gold).");
  });
});
