import { describe, expect, it } from "vitest";
import { renderToStaticMarkup } from "react-dom/server";
import { StyleCells } from "./Strategies";
import { cellNote, feedLine } from "./logic";
import { calibrationState } from "../analytics/Calibration";
import type { StyleCell } from "./types";

const cell = (over: Partial<StyleCell> = {}): StyleCell => ({
  symbol: "XAUUSD", n: 60, mean_r: -0.21, edge: -0.18, refuse: true, paper_n: 12, paper_mean_r: -0.1, paper_t: -0.8, state: "paper", ...over,
});

describe("Per-symbol rows of a main-engine style", () => {
  it("draws one bar and one line per symbol and counts the earned ones", () => {
    const html = renderToStaticMarkup(<StyleCells cells={[cell(), cell({ symbol: "GER40", mean_r: 0.3, edge: 0.2, refuse: false, state: "earned" })]} />);
    expect(html).toContain("Per symbol (2) · 1 earned real");
    expect(html).toContain("paper 12 of 40 · calibration says refuse");
    expect(html).toContain("real on demo (earned on paper, on probation)");
    expect(html).toContain("+0.30R");
  });
  it("renders nothing before the first calibration run", () => {
    expect(renderToStaticMarkup(<StyleCells />)).toBe("");
    expect(renderToStaticMarkup(<StyleCells cells={[]} />)).toBe("");
  });
  it("says when a symbol has too few trades for a verdict", () => {
    expect(cellNote(cell({ edge: null, paper_n: undefined }))).toBe("paper 0 of 40 · too few trades for a verdict");
  });
});

describe("Calibration in the activity feed", () => {
  it("writes the switch and the earn and stop events as sentences", () => {
    expect(feedLine({ ts: "t", event: "calibration_switch", enforce: true, trades: 104, mean_r: -0.2, t: -2.4 }).text).toContain("Switched on: 104 paper trades");
    expect(feedLine({ ts: "t", event: "calibration_switch", enforce: false, trades: 100, mean_r: 0.1, t: 2.1 }).text).toContain("Switched off again");
    expect(feedLine({ ts: "t", event: "cell_earned", symbol: "XAUUSD", style: "SCALP", trades: 41, mean_r: 0.3, t: 2.7 }).tone).toBe("up");
    expect(feedLine({ ts: "t", event: "cell_stopped", symbol: "XAUUSD", style: "SCALP", trades: 10, mean_r: -0.2 }).text).toContain("back on paper");
  });
});

describe("Calibration page state", () => {
  const sw = { enforce: false, refused_n: 0, refused_mean_r: 0, refused_t: 0, need_n: 100, need_t: -2 };
  it("reads on paper with the progress until the switch-on test passes", () => {
    const s = calibrationState({ setting: "auto", switch: sw });
    expect(s.value).toBe("On paper");
    expect(s.hint).toContain("0 of 100 refused paper trades");
  });
  it("reads on only when the test passed and the setting is auto", () => {
    expect(calibrationState({ setting: "auto", switch: { ...sw, enforce: true, refused_n: 120 } }).value).toBe("On (demo)");
    expect(calibrationState({ setting: "shadow", switch: { ...sw, enforce: true } }).value).toBe("On paper");
    expect(calibrationState({ setting: "off", switch: sw }).value).toBe("Off");
  });
  it("says no run yet when the daily job has written nothing", () => {
    expect(calibrationState({ setting: "auto", switch: null }).value).toBe("No run yet");
  });
});
