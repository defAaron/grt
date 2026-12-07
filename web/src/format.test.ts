import { describe, expect, it } from "vitest";
import { ago, band, delayText } from "./format";

describe("format", () => {
  it("bands delays GRT-style", () => {
    expect(band(null)).toBe("unknown");
    expect(band(-61)).toBe("early");
    expect(band(-60)).toBe("ontime");
    expect(band(120)).toBe("ontime");
    expect(band(121)).toBe("late");
    expect(band(301)).toBe("verylate");
  });

  it("describes delays in words, never colour only", () => {
    expect(delayText(0)).toBe("on time");
    expect(delayText(90)).toBe("on time (+2 min)");
    expect(delayText(240)).toBe("4 min late");
    expect(delayText(-180)).toBe("3 min early");
    expect(delayText(null)).toBe("no prediction");
  });

  it("formats ages", () => {
    const now = Date.parse("2026-12-06T20:00:00Z");
    expect(ago(null, now)).toBe("never");
    expect(ago("2026-12-06T19:59:30Z", now)).toBe("30 s ago");
    expect(ago("2026-12-06T19:50:00Z", now)).toBe("10 min ago");
  });
});
