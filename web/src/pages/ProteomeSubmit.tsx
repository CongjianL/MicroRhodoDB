import { useEffect, useRef, useState } from "react";
import { pushHash } from "../app/navigation";
import { href } from "../app/routes";
import { Callout } from "../components/common";
import { LocalIdentification } from "../components/LocalIdentification";
import { fmtInt } from "../lib/format";
import { DAY_MS, identifyJobs } from "../lib/identifyJobs";
import { IdentifyApiError, type createIdentifyApi, type ProteomeLimits } from "../lib/identifyServer";
import { DEFAULT_JOB_OPTIONS } from "../lib/identifySubmission";

const FASTA_ACCEPT = [".fa", ".faa", ".fas", ".fasta", ".pep", ".aa", ".txt"]
  .flatMap((extension) => [extension, `${extension}.gz`]).concat(".gz").join(",");

export function ProteomeSubmit({ api, limits }: { api: ReturnType<typeof createIdentifyApi>; limits: ProteomeLimits }) {
  const [file, setFile] = useState<File | null>(null);
  const [fileOnly, setFileOnly] = useState(false);
  const [error, setError] = useState("");
  const [sending, setSending] = useState(false);
  const [uploaded, setUploaded] = useState(0);
  const [dragging, setDragging] = useState(false);
  const depth = useRef(0);
  const submission = useRef<AbortController | null>(null);
  useEffect(() => () => submission.current?.abort(), []);

  function choose(files: FileList | null) {
    if (!files?.length) return;
    const selected = files[0];
    const max = /\.gz$/i.test(selected.name) ? limits.max_upload_bytes : limits.max_bytes;
    const issue = files.length !== 1 ? "Choose one proteome FASTA file at a time."
      : selected.size > max ? `This file exceeds the upload limit of ${fmtInt(max)} bytes.`
        : selected.size === 0 ? "The FASTA file is empty." : "";
    setError(issue);
    setFile(issue ? null : selected);
  }

  async function submit() {
    if (!file || submission.current) return;
    const controller = new AbortController();
    submission.current = controller;
    setSending(true);
    setUploaded(0);
    setError("");
    try {
      const job = await api.submitProteome(file, fileOnly, controller.signal, (bytes) => {
        if (!controller.signal.aborted) setUploaded(Math.min(100, Math.floor(bytes / file.size * 100)));
      });
      const created = job.submitted ?? new Date().toISOString();
      identifyJobs.add({
        id: job.id, name: file.name.slice(0, 80), created,
        expires: job.expires ?? new Date(Date.parse(created) + 7 * DAY_MS).toISOString(),
        queries: job.queries ?? null, options: DEFAULT_JOB_OPTIONS, search: null, status: "queued",
        kind: "proteome", fileOnly,
      });
      if (!controller.signal.aborted) pushHash(href.identifyJobs());
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure instanceof IdentifyApiError ? failure.message : "The upload failed.");
    } finally {
      submission.current = null;
      if (!controller.signal.aborted) setSending(false);
    }
  }

  return <form className="space-y-5" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
    <section className="card space-y-3 p-4 sm:p-5" aria-labelledby="proteome-upload">
      <h2 id="proteome-upload" className="text-lg">Upload a proteome</h2>
      <div className={`min-w-0 space-y-3 rounded-md border-2 border-dashed p-3 ${dragging ? "border-accent bg-accent-soft" : "border-line bg-canvas"}`}
        data-testid="proteome-dropzone"
        onDragEnter={(event) => {
          if (sending || !event.dataTransfer.types.includes("Files")) return;
          event.preventDefault();
          depth.current++;
          setDragging(true);
        }}
        onDragOver={(event) => { if (event.dataTransfer.types.includes("Files")) event.preventDefault(); }}
        onDragLeave={(event) => {
          if (!event.dataTransfer.types.includes("Files")) return;
          depth.current = Math.max(0, depth.current - 1);
          if (!depth.current) setDragging(false);
        }}
        onDrop={(event) => {
          if (!event.dataTransfer.types.includes("Files")) return;
          event.preventDefault();
          depth.current = 0;
          setDragging(false);
          if (sending) return;
          const { files, items } = event.dataTransfer;
          if (!files.length || Array.from(items).some((item) => item.webkitGetAsEntry?.()?.isDirectory)) {
            setError("Drop a proteome FASTA file here.");
            return;
          }
          choose(files);
        }}>
        <p id="proteome-help" className="text-sm text-ink-2">Choose or drop one protein FASTA file. Gzip is accepted.</p>
        <label className="btn btn-secondary relative cursor-pointer focus-within:outline-2 focus-within:outline-accent">
          Choose proteome FASTA
          <input type="file" accept={FASTA_ACCEPT} disabled={sending}
            className="absolute inset-0 w-full cursor-pointer opacity-0" aria-describedby="proteome-help proteome-limits"
            onChange={(event) => { choose(event.currentTarget.files); event.currentTarget.value = ""; }} />
        </label>
        <p className="wrap-anywhere text-sm font-medium" aria-live="polite">{file?.name}</p>
        <p id="proteome-limits" className="text-sm text-ink-2">
          Up to {fmtInt(limits.max_proteins)} proteins and {fmtInt(limits.max_bytes)} bytes after decompression.
          Proteins outside {fmtInt(limits.min_length)}–{fmtInt(limits.max_length)} amino acids are counted separately.
          {limits.max_domain == null ? null : ` Online scans allow up to ${fmtInt(limits.max_domain)} proteins with a rhodopsin domain.`}
        </p>
      </div>
      <label className="flex items-start gap-2 text-sm">
        <input className="mt-1" type="checkbox" disabled={sending} checked={fileOnly} aria-describedby="proteome-files-help"
          onChange={(event) => setFileOnly(event.currentTarget.checked)} />
        Download files only
      </label>
      <p id="proteome-files-help" className="text-sm text-ink-2">Get the result files without opening individual protein reports.</p>
    </section>
    <Callout tone="info" title="Before you submit">
      <p>Your proteome is sent to a server in the United States. Do not submit confidential or unpublished sequences. <LocalIdentification /></p>
      <p className="mt-2">The uploaded proteome is deleted when the scan finishes. Results expire 7 days after submission.</p>
    </Callout>
    {error ? <p role="alert" className="text-sm text-danger">{error}</p> : null}
    {sending ? <div className="space-y-1 text-sm">
      <p>{uploaded}% uploaded</p>
      <progress aria-label="Proteome upload progress" max={100} value={uploaded} className="identify-progress block h-1.5 w-full" />
    </div> : null}
    <div className="flex flex-wrap items-center gap-3">
      <button type="submit" className="btn btn-primary" disabled={sending || !file}>
        {sending ? (uploaded === 100 ? "Checking FASTA…" : "Uploading…") : "Scan proteome"}
      </button>
      <p className="text-sm text-ink-2">You can follow the scan on Your jobs.</p>
    </div>
  </form>;
}
