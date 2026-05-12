import { describe, it, expect, vi, beforeEach, afterEach } from "vitest";
import { isNextCalendarDayET, isInOddsRange, normalizeTeamName } from "../lib/odds.js";

describe("isNextCalendarDayET", () => {
  it("returns true for a UTC string that is tomorrow in ET", () => {
    // Freeze time: May 11 2026 at 23:00 ET (= May 12 2026 03:00 UTC)
    const fakeNow = new Date("2026-05-12T03:00:00Z");
    vi.setSystemTime(fakeNow);

    // A game starting May 12 2026 at 17:00 ET = May 12 2026 21:00 UTC
    const gameUTC = "2026-05-12T21:00:00Z";
    expect(isNextCalendarDayET(gameUTC)).toBe(true);
  });

  it("returns false for a game happening today in ET", () => {
    const fakeNow = new Date("2026-05-12T03:00:00Z"); // still May 11 ET
    vi.setSystemTime(fakeNow);

    // A game on May 11 2026 at 19:00 ET = May 11 2026 23:00 UTC
    const gameUTC = "2026-05-11T23:00:00Z";
    expect(isNextCalendarDayET(gameUTC)).toBe(false);
  });

  it("returns false for a game two days out", () => {
    const fakeNow = new Date("2026-05-12T03:00:00Z");
    vi.setSystemTime(fakeNow);

    const gameUTC = "2026-05-13T21:00:00Z";
    expect(isNextCalendarDayET(gameUTC)).toBe(false);
  });
});

describe("isInOddsRange", () => {
  it("returns true for -150", () => expect(isInOddsRange(-150)).toBe(true));
  it("returns true for +200", () => expect(isInOddsRange(200)).toBe(true));
  it("returns true for -110", () => expect(isInOddsRange(-110)).toBe(true));
  it("returns false for -151", () => expect(isInOddsRange(-151)).toBe(false));
  it("returns false for +201", () => expect(isInOddsRange(201)).toBe(false));
  it("returns false for +350", () => expect(isInOddsRange(350)).toBe(false));
});

describe("normalizeTeamName", () => {
  it("lowercases and strips city prefix", () => {
    expect(normalizeTeamName("San Antonio Spurs")).toBe("spurs");
  });
  it("handles single-word team names", () => {
    expect(normalizeTeamName("Lakers")).toBe("lakers");
  });
  it("handles full city+name from Odds API", () => {
    expect(normalizeTeamName("Los Angeles Lakers")).toBe("lakers");
  });
  it("handles two-word team names correctly", () => {
    expect(normalizeTeamName("Golden State Warriors")).toBe("warriors");
  });
  it("handles already-normalized names", () => {
    expect(normalizeTeamName("lakers")).toBe("lakers");
  });
});

// Cleanup fake timers after each test
beforeEach(() => { vi.useFakeTimers(); });
afterEach(() => { vi.useRealTimers(); });
