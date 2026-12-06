import { describe, expect, it } from "vitest";
import { apiBase } from "./api";

describe("apiBase", () => {
  it("defaults to same-origin /api", () => {
    expect(apiBase({})).toBe("/api");
    expect(apiBase({ VITE_API_BASE_URL: "  " })).toBe("/api");
  });

  it("prefers VITE_API_BASE_URL, then the older VITE_API_BASE", () => {
    expect(apiBase({ VITE_API_BASE_URL: "https://bus.example.com/api/" })).toBe("https://bus.example.com/api");
    expect(apiBase({ VITE_API_BASE: "http://127.0.0.1:8000" })).toBe("http://127.0.0.1:8000");
    expect(apiBase({ VITE_API_BASE_URL: "https://a.example/api", VITE_API_BASE: "/old" })).toBe("https://a.example/api");
  });
});
