import { describe, expect, it, vi } from "vitest";
import {
  createIdentifyJobs, DAY_MS, defaultJobName, IDENTIFY_JOBS_KEY, isExpired, JOB_HISTORY_MS, type IdentifyJob,
} from "../../src/lib/identifyJobs";
import { DEFAULT_IDENTIFY_SEARCH, DEFAULT_JOB_OPTIONS } from "../../src/lib/identifySubmission";

const now = Date.now();
const iso = (time: number) => new Date(time).toISOString();

function job(n: number, extra: Partial<IdentifyJob> = {}): IdentifyJob {
  return {
    id: String(n).padStart(32, "a"), name: `query_${n}`, created: iso(now - DAY_MS + n), expires: iso(now + DAY_MS),
    queries: 1, options: DEFAULT_JOB_OPTIONS, search: DEFAULT_IDENTIFY_SEARCH, status: "queued", ...extra,
  };
}

function storage(initial: unknown) {
  const values = new Map([[IDENTIFY_JOBS_KEY, JSON.stringify(initial)]]);
  return {
    getItem: vi.fn((key: string) => values.get(key) ?? null),
    setItem: vi.fn((key: string, value: string) => { values.set(key, value); }),
  };
}

describe("Identify job registry", () => {
  it("keeps valid entries and ignores malformed metadata, summaries and duplicate IDs", () => {
    const summary = { type_I_rhodopsin: 1, heliorhodopsin: 0, rhodopsin_like_not_type_I: 0, not_a_rhodopsin: 0 };
    const valid = job(2, { status: "done", summary });
    const stored = storage([
      null, {}, valid, job(1), { ...valid, created: iso(now - DAY_MS * 2), name: "older" },
      job(3, { id: "../invalid" }), job(4, { created: "tomorrow" }), job(5, { queries: -1 }),
      { ...job(6), status: "finished" }, { ...job(7), options: { tm: true } },
      job(8, { search: { ...DEFAULT_IDENTIFY_SEARCH, evalue: 0 } }), job(9, { summary: { ...summary, heliorhodopsin: -1 } }),
    ]);
    const registry = createIdentifyJobs(() => stored);
    expect(registry.getSnapshot()).toEqual({ jobs: [valid, job(1)], storageAvailable: true });
    stored.getItem.mockReturnValueOnce("{ malformed");
    registry.refresh();
    expect(registry.getSnapshot()).toEqual({ jobs: [], storageAvailable: true });
  });

  it("caps the registry at the 100 newest jobs on reads and writes", () => {
    const stored = storage(Array.from({ length: 105 }, (_, n) => job(n)));
    const registry = createIdentifyJobs(() => stored);
    expect(registry.getSnapshot().jobs).toHaveLength(100);
    expect(registry.getSnapshot().jobs.at(-1)).toEqual(job(5));
    registry.add(job(105));
    expect(registry.getSnapshot().jobs[0]).toEqual(job(105));
    expect(registry.getSnapshot().jobs.at(-1)).toEqual(job(6));
    expect(JSON.parse(stored.getItem(IDENTIFY_JOBS_KEY)!)).toHaveLength(100);
  });

  it("keeps expired jobs through the retention period, then prunes them", () => {
    const expired = job(1, { created: iso(now - 40 * DAY_MS), expires: iso(now - 29 * DAY_MS) });
    const stale = job(2, { created: iso(now - 40 * DAY_MS), expires: iso(now - JOB_HISTORY_MS) });
    const stored = storage([stale, expired]);
    const registry = createIdentifyJobs(() => stored);
    expect(isExpired(expired)).toBe(true);
    expect(registry.getSnapshot().jobs).toEqual([expired]);
    registry.prune();
    expect(JSON.parse(stored.getItem(IDENTIFY_JOBS_KEY)!)).toEqual([expired]);
  });

  it("keeps working with blocked storage access, reads or writes", () => {
    const refused = () => { throw new Error("storage unavailable"); };
    const blocked = storage([job(1)]);
    const unreadable = storage([]);
    blocked.setItem.mockImplementation(refused);
    unreadable.getItem.mockImplementation(refused);
    for (const registry of [
      createIdentifyJobs(refused), createIdentifyJobs(() => unreadable), createIdentifyJobs(() => blocked),
    ]) {
      registry.add(job(2));
      registry.update(job(2).id, (saved) => ({ ...saved, status: "running" }));
      expect(registry.getSnapshot().storageAvailable).toBe(false);
      expect(registry.getSnapshot().jobs[0]).toMatchObject({ id: job(2).id, status: "running" });
      registry.remove(job(2).id);
      expect(registry.getSnapshot().jobs.every(({ id }) => id !== job(2).id)).toBe(true);
    }
  });

  it("preserves local names and settings when remembering a known ID and merges changes from another tab", () => {
    const stored = storage([job(1)]);
    const registry = createIdentifyJobs(() => stored);
    registry.getSnapshot();
    stored.setItem(IDENTIFY_JOBS_KEY, JSON.stringify([job(1), job(2)]));
    registry.add(job(1, { name: "Replacement" }));
    expect(registry.getSnapshot().jobs).toEqual([job(2), job(1)]);
  });

  it("uses the first query ID and appends the number of remaining queries", () => {
    expect(defaultJobName("protein_1", 1)).toBe("protein_1");
    expect(defaultJobName("protein_1", 4)).toBe("protein_1 +3 more");
  });
});
