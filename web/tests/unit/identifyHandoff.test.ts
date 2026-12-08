import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { storeSearchFasta, takeSearchFasta } from "../../src/lib/identifyHandoff";

describe("Search to Identify handoff", () => {
  beforeEach(() => {
    const pending = new Map<string, string>();
    vi.stubGlobal("sessionStorage", {
      getItem: (key: string) => pending.get(key) ?? null,
      setItem: (key: string, value: string) => pending.set(key, value),
      removeItem: (key: string) => pending.delete(key),
    });
  });
  afterEach(() => vi.unstubAllGlobals());

  it("wraps plain text in FASTA and consumes it once", () => {
    storeSearchFasta("  MKTAY\nIAKQR\n");
    expect(takeSearchFasta()).toBe(">query\nMKTAY\nIAKQR");
    expect(takeSearchFasta()).toBeNull();
  });

  it("keeps the existing FASTA header", () => {
    storeSearchFasta("\n>original description\nMKTAY\nIAKQR");
    expect(takeSearchFasta()).toBe(">original description\nMKTAY\nIAKQR");
  });

  it("clears any pending handoff for an empty query", () => {
    storeSearchFasta("MKTAY");
    storeSearchFasta("  \n");
    expect(takeSearchFasta()).toBeNull();
  });

  it("allows navigation when session storage is blocked", () => {
    const blocked = () => { throw new DOMException("Storage is blocked", "SecurityError"); };
    vi.stubGlobal("sessionStorage", { setItem: blocked, getItem: blocked });
    expect(() => storeSearchFasta("MKTAY")).not.toThrow();
    expect(takeSearchFasta()).toBeNull();
  });
});
