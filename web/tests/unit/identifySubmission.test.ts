import { expect, it, vi } from "vitest";
import { createIdentifyApi } from "../../src/lib/identifyServer";
import { DEFAULT_IDENTIFY_SEARCH, DEFAULT_JOB_OPTIONS, searchFields, submissionSettings } from "../../src/lib/identifySubmission";

const fasta = ">query_1\nMKVLLAFVLWFGYTIPEKILNSFLTLVGLY";
const fetcher = vi.fn<typeof fetch>().mockImplementation(async () => Response.json({ id: "x".repeat(32) }, { status: 202 }));
const api = createIdentifyApi("https://identify.example.org", fetcher);

it("sends FASTA, both analyses and the default search settings as a JSON body", async () => {
  await api.submit(fasta, undefined, submissionSettings(DEFAULT_JOB_OPTIONS, searchFields()));
  const request = fetcher.mock.lastCall?.[1];
  expect(request?.headers).toEqual({ "Content-Type": "application/json" });
  expect(JSON.parse(String(request?.body))).toEqual({ fasta, ...DEFAULT_IDENTIFY_SEARCH, tm: true, nearest: true });
});

it("sends the toggles and numeric search values without the job name", async () => {
  const options = { tm: false, nearest: false };
  const fields = { level: "E2", maximum: "12", evalue: "1e-8", identity: "75.5" };
  await api.submit(fasta, undefined, submissionSettings(options, fields));
  expect(JSON.parse(String(fetcher.mock.lastCall?.[1]?.body))).toEqual({
    fasta, ...options, reference_set: "E2", max_nearest: 12, evalue: 1e-8, min_identity: 75.5,
  });
});

it("uses valid defaults for unfinished edits in disabled nearest fields", () => {
  expect(submissionSettings({ tm: true, nearest: false }, { level: "E5", maximum: "99", evalue: "", identity: "101" }))
    .toEqual({ ...DEFAULT_IDENTIFY_SEARCH, tm: true, nearest: false });
});
