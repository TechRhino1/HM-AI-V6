import { describe, expect, it } from "vitest";
import { orderEdit } from "./PendingOrders";

describe("orderEdit", () => {
  const f = { price: "1.2", sl: "1.1", tp: "1.4" };
  it("clears an existing target when the field is emptied", () => {
    expect(orderEdit({ tp: 1.4 }, { ...f, tp: "" }).body?.tp).toBe(0);
    expect(orderEdit({ tp: 0 }, { ...f, tp: "" }).body?.tp).toBeUndefined();
  });
  it("refuses an empty or unreadable price or stop instead of ignoring it", () => {
    for (const bad of [{ ...f, sl: "" }, { ...f, price: "" }, { ...f, price: "1,2" }, { ...f, tp: "x" }]) {
      const r = orderEdit({ tp: 1.4 }, bad);
      expect(r.body).toBeUndefined();
      expect(r.error).toBeTruthy();
    }
  });
});
