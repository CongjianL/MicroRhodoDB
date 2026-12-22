import { describe, expect, it, vi } from "vitest";
import { resolveIdentifyApiOrigin } from "../../src/lib/identifyConfig";
import { createIdentifyApi } from "../../src/lib/identifyServer";

const origin = "https://identify.example.org";
const id = "aB_01-XYZ".padEnd(32, "x");
const healthy = { accepting_jobs: true, dataset_release: "2.2.0", release_tag: "v2.2.0",
  fasta_limits: { max_sequences: 501, max_bytes: 1_000_001, min_length: 29, max_length: 5001 } };
const json = (body: unknown, status = 200, headers: Record<string, string> = {}) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json", ...headers } });
const waitForAbort: typeof fetch = (_, init) => new Promise((_, reject) => {
  init?.signal?.addEventListener("abort", () => reject(init.signal?.reason));
});

describe("identification API origin", () => {
  const production = "https://microrhododb.org";
  it.each([
    [undefined, production], ["", production], [origin, origin], [origin + "/", origin],
    ["HTTPS://Identify.Example.org:443/", origin],
    ["http://localhost:8000", "http://localhost:8000"], ["http://127.0.0.1:8000", "http://127.0.0.1:8000"],
    ["http://127.1:8000", production], ["http://example.org", production], ["https://example.org:99999", production],
    [origin + "/api", production], [origin + "/./", production], [origin + "?", production], [origin + "#", production],
    ["https://user:secret@identify.example.org", production], ["https://identify.example.org;img-src", production],
    ["https://example.org\\", production], ["https://example.org\n", production], ["https://example.org\x00", production],
    ["//example.org", production], ["javascript:alert(1)", production],
  ])("resolves %s to %s", (value, expected) => expect(resolveIdentifyApiOrigin(value)).toBe(expected));
});

describe("identification API client", () => {
  it("uploads the original gzip file and reads the proteome progress and summary", async () => {
    const proteome_limits = { accepting_jobs: true, max_proteins: 100000, max_bytes: 50000000,
      max_upload_bytes: 50500000, min_length: 30, max_length: 5000, rate_limit: 3, max_domain: 2000 };
    const file = new File([new Uint8Array([31, 139])], "organism.faa.gz");
    const summary = { total_proteins: 10, with_domain: 1, without_domain: 7, too_short: 1, too_long: 1,
      nucleotide_like: 1, novel_family_hits: [{ query: "q1", novel_family_hit: "bestrhodopsin" }] };
    const open = vi.fn();
    const setHeader = vi.fn();
    const onProgress = vi.fn();
    class TestUpload {
      readonly upload = new EventTarget();
      readonly status = 202;
      readonly responseText = JSON.stringify({ id, queries: 10 });
      readonly open = open;
      readonly setRequestHeader = setHeader;
      onload?: () => void;
      onloadend?: () => void;
      getResponseHeader() { return null; }
      send(body: File) {
        expect(body).toBe(file);
        this.upload.dispatchEvent(Object.assign(new Event("progress"), { loaded: 1 }));
        this.onload?.();
        this.onloadend?.();
      }
    }
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(json({ ...healthy, proteome_limits }))
      .mockResolvedValueOnce(json({ id, queries: 10, kind: "proteome", file_only: true, status: "running",
        submitted: "2026-12-07T10:00:00Z", expires: "2026-12-14T10:00:00Z",
        stage: { step: 1, of: 1, stage: "scan", label: "Scanning proteins", proteins_scanned: 0, proteins_total: 10 } }))
      .mockResolvedValueOnce(json(summary))
      .mockResolvedValueOnce(json({ ...summary, total_proteins: 9 }));
    const api = createIdentifyApi(origin, fetcher);
    expect((await api.health()).proteome_limits).toEqual(proteome_limits);
    vi.stubGlobal("XMLHttpRequest", TestUpload);
    try {
      expect(await api.submitProteome(file, true, undefined, onProgress)).toEqual({ id, queries: 10 });
      expect(open).toHaveBeenCalledWith("POST", `${origin}/api/proteome-jobs?file_only=true`);
      expect(setHeader).toHaveBeenCalledWith("Content-Type", "application/gzip");
      expect(onProgress).toHaveBeenCalledWith(1);
    } finally {
      vi.unstubAllGlobals();
    }
    expect(await api.status(id)).toMatchObject({ kind: "proteome", fileOnly: true,
      stage: { proteinsScanned: 0, proteinsTotal: 10 } });
    expect(await api.proteomeSummary(id)).toEqual(summary);
    await expect(api.proteomeSummary(id)).rejects.toThrow("unexpected response");
  });

  it("checks health, posts FASTA as plain text, reads job status and uses absolute verdict URLs", async () => {
    const status = {
      status: "queued", position: 2, error: null, submitted: "2026-12-07T10:00:00Z", expires: "2026-12-14T10:00:00Z",
    };
    const fetcher = vi.fn<typeof fetch>()
      .mockResolvedValueOnce(json(healthy))
      .mockResolvedValueOnce(json({ id }, 202))
      .mockResolvedValueOnce(json({ id, ...status }))
      .mockResolvedValueOnce(json({ verdicts: [] }));
    const api = createIdentifyApi(origin, fetcher);
    const fasta = ">q\nMKTAYIAKQRQISFVKSHFSRQLEERLGLIEVQAPILSRVGDGTQDNLSGAEK\n";
    expect(await api.health()).toEqual(healthy);
    expect(await api.submit(fasta)).toEqual({ id });
    expect(await api.status(id)).toEqual(status);
    expect(await api.verdicts(id)).toBe('{"verdicts":[]}');
    expect(api.verdictsUrl(id, "tsv")).toBe(`${origin}/api/jobs/${id}/verdicts.tsv`);
    expect(fetcher.mock.calls.map(([url]) => url)).toEqual([
      `${origin}/api/health`, `${origin}/api/jobs`, `${origin}/api/jobs/${id}`, api.verdictsUrl(id, "json"),
    ]);
    expect(fetcher.mock.calls[1][1]).toMatchObject({
      method: "POST", headers: { "Content-Type": "text/plain" }, body: fasta,
      credentials: "omit", cache: "no-store", redirect: "error",
    });
    for (const [, init] of fetcher.mock.calls) {
      expect(init?.referrerPolicy).toBe("no-referrer");
      expect(new Headers(init?.headers).has("Authorization")).toBe(false);
    }
  });

  it("allows health responses without valid advertised FASTA bounds", async () => {
    const api = createIdentifyApi(origin, vi.fn<typeof fetch>().mockResolvedValue(json({ ...healthy, fasta_limits: { max_bytes: "wrong" } })));
    expect((await api.health()).fasta_limits).toBeNull();
  });

  it.each([
    [400, "invalid_fasta", "the FASTA has no header", null, "the FASTA has no header"],
    [404, "not_found", "no such job", null, "This identification job has expired or its link is unknown."],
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
    expect(() => api.verdictsUrl("../wrong", "json")).toThrow("link is invalid");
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

  it("gives proteome verdict downloads two minutes including reading the body", async () => {
    vi.useFakeTimers();
    try {
      const fetcher = vi.fn<typeof fetch>().mockImplementation(async (_, init) => {
        const body = new ReadableStream({
          start(controller) {
            init?.signal?.addEventListener("abort", () => controller.error(init.signal?.reason), { once: true });
          },
        });
        return new Response(body, { headers: { "Content-Type": "application/json" } });
      });
      const promise = createIdentifyApi(origin, fetcher).verdicts(id, undefined, true);
      const assertion = expect(promise).rejects.toThrow("took too long");
      await vi.advanceTimersByTimeAsync(119_999);
      expect(fetcher.mock.calls[0][1]?.signal?.aborted).toBe(false);
      await vi.advanceTimersByTimeAsync(1);
      await assertion;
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
        "The submission timed out. The server may have queued your job. The result link is unknown.",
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
