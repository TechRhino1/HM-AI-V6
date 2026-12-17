import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { FeaturesView } from "./Features";
import type { FeatureRow } from "./types";

const row = (over: Partial<FeatureRow>): FeatureRow => ({ key: "a.b", label: "Final check", group: "safety", on: true, note: "n", confirm: false, restart_needed: false, ...over });

describe("Features", () => {
  it("shows what is off, counts it per group, and gives every feature a switch", () => {
    const html = renderToStaticMarkup(<FeaturesView onSet={() => undefined} rows={[
      row({}), row({ key: "c.d", label: "Calibrated swing entries", group: "entries", on: false, restart_needed: true })]} />);
    expect(html).toContain("1 off");
    expect(html).toContain("All on");
    expect(html).toContain('aria-label="Calibrated swing entries"');
    expect(html.match(/type="checkbox"/g)).toHaveLength(2);
    expect(html.match(/checked=""/g)).toHaveLength(1);
    expect(html).toContain("when the engine restarts");
  });
});
