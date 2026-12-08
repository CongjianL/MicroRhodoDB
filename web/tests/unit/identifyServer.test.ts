import { describe, expect, it, vi } from "vitest";
import { resolveIdentifyApiOrigin } from "../../src/lib/identifyConfig";
import { createIdentifyApi } from "../../src/lib/identifyServer";

const origin = "https://identify.example.org";
const id = "aB_01-XYZ".padEnd(32, "x");
const healthy = { accepting_jobs: true, dataset_release: "1.7.0", release_tag: "v1.7.0",
  fasta_limits: { max_sequences: 501, max_bytes: 1_000_001, min_length: 29, max_length: 5001 } };
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
const waitForAbort: typeof fetch = (_, init) => new Promise((_, reject) => {
  init?.signal?.addEventListener("abort", () => reject(init.signal?.reason));
});

describe("identification API origin", () => {
  it.each([
    [undefined, null], ["", null], [origin, origin], [origin + "/", origin],
    ["HTTPS://Identify.Example.org:443/", origin],
    ["http://localhost:8000", "http://localhost:8000"], ["http://127.0.0.1:8000", "http://127.0.0.1:8000"],
    ["http://127.1:8000", null], ["http://example.org", null], ["https://example.org:99999", null],
    [origin + "/api", null], [origin + "/./", null], [origin + "?", null], [origin + "#", null],
    ["https://user:secret@identify.example.org", null], ["https://identify.example.org;img-src", null],
    ["https://example.org\\", null], ["https://example.org\n", null], ["https://example.org\x00", null],
    ["//example.org", null], ["javascript:alert(1)", null],
  ])("resolves %s to %s", (value, expected) => expect(resolveIdentifyApiOrigin(value)).toBe(expected));
});

describe("identification API client", () => {
  it("posts FASTA as plain text and sends job IDs only as bearer credentials", async () => {
    const status = {
      status: "queued", position: 2, error: null, submitted: "2026-12-07T10:00:00Z", expires: "2026-12-14T10:00:00Z",
    };
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(json(healthy))
      .mockResolvedValueOnce(json({ id }, 202))
      .mockResolvedValueOnce(json({ id, ...status }))
      .mockResolvedValueOnce(json({ verdicts: [] }))
      .mockResolvedValueOnce(new Response("query\tdetection\n", { headers: { "Content-Type": "text/tab-separated-values; charset=utf-8" } }));
    const api = createIdentifyApi(origin, fetcher);
    const fasta = ">q\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEK\n";
    expect(await api.health()).toEqual(healthy);
    expect(await api.submit(fasta)).toEqual({ id });
    expect(await api.status(id)).toEqual(status);
    expect(await api.verdicts(id)).toBe('{"verdicts":[]}');
    expect(await api.verdicts(id, "tsv")).toBe("query\tdetection\n");
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      `${origin}/api/health`, `${origin}/api/jobs`, `${origin}/api/job`, `${origin}/api/job/verdicts.json`, `${origin}/api/job/verdicts.tsv`,
    ]);
    expect(fetcher.mock.calls[1][1]).toMatchObject({
      method: "POST", headers: { "Content-Type": "text/plain" }, body: fasta,
      credentials: "omit", cache: "no-store", redirect: "error", referrerPolicy: "no-referrer",
    });
    for (const [, init] of fetcher.mock.calls.slice(2)) {
      expect(init).toMatchObject({ headers: { Authorization: `Bearer ${id}` }, redirect: "error", referrerPolicy: "no-referrer" });
    }
  });

  it("allows health responses without valid advertised FASTA bounds", async () => {
    const api = createIdentifyApi(origin, vi.fn<typeof fetch>().mockResolvedValue(json({ ...healthy, fasta_limits: { max_bytes: "wrong" } })));
    expect((await api.health()).fasta_limits).toBeNull();
  });

  it.each([
    [400, "invalid_fasta", "the FASTA has no header", null, "the FASTA has no header"],
    [404, "not_found", "no such job", null, "This identification job has expired or its ID is unknown."],
    [405, "method_not_allowed", "", null, "The identification server does not support this request."],
    [409, "not_done", "", null, "Verdicts are available after the job finishes successfully."],
    [413, "too_large", "larger than 1 MB", null, "larger than 1 MB"],
    [415, "unsupported_media_type", "send the FASTA as text/plain", null, "send the FASTA as text/plain"],
    [429, "rate_limited", "", 90, "The submission rate limit was reached. Try again in 90 seconds."],
    [500, "internal", "the server could not store the job", null, "the server could not store the job"],
    [503, "busy", "", 1, "The identification server is busy. Try again in 1 second."],
    [503, "unavailable", "", 3600, "The identification server is unavailable. Try again in 3,600 seconds."],
  ])("maps HTTP %d (%s) to a readable error", async (status, error, detail, retryAfter, message) => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(json({ error, detail }, status,
      retryAfter === null ? {} : { "Retry-After": String(retryAfter) }));
    await expect(createIdentifyApi(origin, fetcher).submit("")).rejects.toMatchObject({ message, retryAfter, status });
  });

  it("treats a health 503 response as unavailable", async () => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(json({
      status: "unavailable", accepting_jobs: false, dataset_release: null, release_tag: null,
    }, 503));
    await expect(createIdentifyApi(origin, fetcher).health()).rejects.toThrow("identification server is unavailable");
  });

  it.each([
    { dataset_release: undefined },
    { dataset_release: 1.7 },
    { release_tag: null },
    { release_tag: " " },
  ])("refuses health responses with incomplete release metadata (%j)", async (fields) => {
    const fetcher = vi.fn<typeof fetch>().mockResolvedValue(json({ ...healthy, ...fields }));
    await expect(createIdentifyApi(origin, fetcher).health()).rejects.toThrow("unexpected response");
  });

  it("accepts Retry-After as an HTTP date and ignores invalid header values", async () => {
    vi.useFakeTimers();
    try {
      vi.setSystemTime(new Date("2026-12-07T10:00:00Z"));
      const fetcher = vi.fn<typeof fetch>()
        .mockResolvedValueOnce(json({}, 429, { "Retry-After": "Mon, 07 Dec 2026 10:00:30 GMT" }))
        .mockResolvedValueOnce(json({}, 429, { "Retry-After": "soon" }));
      const api = createIdentifyApi(origin, fetcher);
      await expect(api.submit("")).rejects.toMatchObject({ retryAfter: 30 });
      await expect(api.submit("")).rejects.toMatchObject({ retryAfter: null });
    } finally {
      vi.useRealTimers();
    }
  });

  it("handles network/CORS failures, proxy pages and invalid server data", async () => {
    const html = (status: number) => new Response("<h1>Bad gateway</h1>", { status, headers: { "Content-Type": "text/html" } });
    const fetcher = vi.fn<typeof fetch>()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce(html(502))
      .mockResolvedValueOnce(html(200))
      .mockResolvedValueOnce(html(200))
      .mockResolvedValueOnce(json({ ...healthy, accepting_jobs: "true" }))
      .mockResolvedValueOnce(json({ id: "../wrong" }));
    const api = createIdentifyApi(origin, fetcher);
    await expect(api.health()).rejects.toThrow("Could not reach the identification server");
    await expect(api.health()).rejects.toThrow("unexpected response");
    await expect(api.health()).rejects.toThrow("unexpected response");
    await expect(api.verdicts(id)).rejects.toThrow("unexpected response");
    await expect(api.health()).rejects.toThrow("unexpected response");
    await expect(api.submit("")).rejects.toThrow("unexpected response");
    await expect(api.verdicts("../wrong")).rejects.toThrow("ID is invalid");
  });

  it.each(["health", "status", "verdicts"] as const)("times out a %s request after 8 seconds", async (method) => {
    vi.useFakeTimers();
    try {
      const fetcher = vi.fn(waitForAbort);
      const api = createIdentifyApi(origin, fetcher);
      const result = method === "health" ? api.health() : api[method](id);
      const assertion = expect(result).rejects.toThrow("The identification server took too long to respond. Try again later.");
      await vi.advanceTimersByTimeAsync(7_999);
      expect(fetcher.mock.calls[0][1]?.signal?.aborted).toBe(false);
      await vi.advanceTimersByTimeAsync(1);
      await assertion;
      expect(fetcher.mock.calls[0][1]?.signal?.aborted).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });

  it("allows 120 seconds to submit and explains that a timed-out job may already be queued", async () => {
    vi.useFakeTimers();
    try {
      const fetcher = vi.fn(waitForAbort);
      const result = createIdentifyApi(origin, fetcher).submit(">query\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEV\n");
      const assertion = expect(result).rejects.toThrow(
        "The submission timed out. The server may have queued your job. The job ID is unknown.",
      );
      await vi.advanceTimersByTimeAsync(119_999);
      expect(fetcher.mock.calls[0][1]?.signal?.aborted).toBe(false);
      await vi.advanceTimersByTimeAsync(1);
      await assertion;
      expect(fetcher.mock.calls[0][1]?.signal?.aborted).toBe(true);
    } finally {
      vi.useRealTimers();
    }
  });
});
