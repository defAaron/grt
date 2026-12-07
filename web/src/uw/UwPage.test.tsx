import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import UwPage from "./UwPage";
import { NOW, healthFixture, stopFixture } from "./fixtures";

type Reply = { status: number; body?: unknown } | Error;

function mockApi(stop: Reply | (() => Reply), health: Reply = { status: 200, body: healthFixture() }) {
  const calls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      calls.push(url);
      const reply = url.includes("/health") ? health : typeof stop === "function" ? stop() : stop;
      if (reply instanceof Error) throw reply;
      return { ok: reply.status < 400, status: reply.status, json: async () => reply.body } as Response;
    }),
  );
  return calls;
}

async function flush() {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(0);
  });
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ["setInterval", "clearInterval", "setTimeout", "clearTimeout", "Date"] });
  vi.setSystemTime(NOW);
  localStorage.clear();
  window.history.replaceState(null, "", "/");
});

afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("UwPage", () => {
  it("shows a loading state, then the next ION arrival at UW Station", async () => {
    const calls = mockApi({ status: 200, body: stopFixture() });
    render(<UwPage />);
    expect(screen.getByText(/Loading live arrivals/)).toBeTruthy();
    await flush();
    expect(calls).toContain("/api/stop/6004?recent_minutes=120");
    expect(screen.getByLabelText("Next arrival").textContent).toContain("3 min late");
    expect(screen.getByText("ION 301 southbound").getAttribute("aria-pressed")).toBe("true");
    expect(window.location.search).toBe("?stop=6004");
    expect(screen.queryByRole("status")).toBeNull(); // no stale banner
  });

  it("switches stops from the presets and remembers the choice", async () => {
    const calls = mockApi({ status: 200, body: stopFixture({ stop_id: "1123", mode: "bus" }) });
    render(<UwPage />);
    await flush();
    fireEvent.click(screen.getByText("Davis Centre #1123"));
    await flush();
    expect(calls).toContain("/api/stop/1123?recent_minutes=120");
    expect(localStorage.getItem("grt.uw.stop")).toBe("1123");
  });

  it("shows an error with a retry when the API is unreachable", async () => {
    let reply: Reply = new TypeError("network down");
    mockApi(() => reply);
    render(<UwPage />);
    await flush();
    expect(screen.getByRole("alert").textContent).toContain("Can't reach the delay service");
    reply = { status: 200, body: stopFixture() };
    fireEvent.click(screen.getByText("Try again"));
    await flush();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(screen.getByLabelText("Next arrival").textContent).toContain("3 min late");
  });

  it("says so when the stop isn't in the schedule", async () => {
    window.history.replaceState(null, "", "/?stop=99999");
    mockApi({ status: 404 });
    render(<UwPage />);
    await flush();
    expect(screen.getByRole("alert").textContent).toContain("No stop #99999");
    expect(screen.queryByText("Try again")).toBeNull();
  });

  it("warns when live data is stale", async () => {
    mockApi({ status: 200, body: stopFixture({ as_of: "2026-12-06T19:50:00Z" }) });
    render(<UwPage />);
    await flush();
    expect(screen.getByRole("status").textContent).toContain("Live data is delayed (last update 10 min ago)");
  });

  it("keeps the last data, marked stale, when a refresh fails", async () => {
    let reply: Reply = { status: 200, body: stopFixture() };
    mockApi(() => reply);
    render(<UwPage />);
    await flush();
    reply = { status: 500 };
    await act(async () => {
      await vi.advanceTimersByTimeAsync(15_000);
    });
    expect(screen.getByRole("status").textContent).toContain("Couldn't refresh");
    expect(screen.getByLabelText("Next arrival").textContent).toContain("3 min late");
  });

  it("carries the disclaimer and attribution, and no logos", async () => {
    mockApi({ status: 200, body: stopFixture() });
    const { container } = render(<UwPage />);
    await flush();
    const footer = container.querySelector("footer")!.textContent!;
    expect(footer).toContain("Unofficial student project.");
    expect(footer).toContain("Not affiliated with or endorsed by Grand River Transit or the Region of Waterloo");
    expect(footer).toContain("Data Source: Environment and Climate Change Canada");
    expect(container.querySelectorAll("img, svg, picture")).toHaveLength(0);
  });
});
