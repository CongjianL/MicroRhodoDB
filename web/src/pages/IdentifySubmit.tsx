import { useEffect, useMemo, useRef, useState } from "react";
import { pushHash } from "../app/navigation";
import { href } from "../app/routes";
import { IdentifyAnalyses } from "../components/IdentifyAnalyses";
import { LocalIdentification } from "../components/LocalIdentification";
import { Callout } from "../components/common";
import { loadManifest } from "../data/loaders";
import { RELEASE_LABEL } from "../data/release";
import type { IdentifyDraft } from "../lib/identifyDraft";
import { decodeFasta, fastaTooLarge, inspectFasta } from "../lib/identifyFasta";
import { DAY_MS, defaultJobName, identifyJobs } from "../lib/identifyJobs";
import { IdentifyApiError, identifyApi, type IdentifyHealth } from "../lib/identifyServer";
import { DEFAULT_JOB_OPTIONS, searchFields, submissionSettings } from "../lib/identifySubmission";
import { ProteomeSubmit } from "./ProteomeSubmit";

// Bacteriorhodopsin and ubiquitin from tests/data/identify/queries.faa.
const EXAMPLE = `>P02945 bacteriorhodopsin
MLELLPTAVEGVSQAQITGRPEWIWLALGTALMGLGTLYFLVKGMGVSDPDAKKFYAITTLVPAIAFTMYLSMLLGYGLTMVPFGGEQNPIYWARYADWLFTTPLLLLDLALLVDADQGTILALVGADGIMIGTGLVGALTKVYSYRFVWWAISTAAMLYILYVLFFGFTSKAESMRPEVASTFKVLRNVTVVLWSAYPVVWLIGSEGAGIVPLNIETLLFMVLDVSAKVGFGLILLRSRAIFGEAEAPEPSAGDGAAATSD
>ubiquitin
MQIFVKTLTGKTITLEVEPSDTIENVKAKIQDKEGIPPDQQRLIFAGKQLEDGRTLSDYNIQKESTLHLVLRLRGG
`;

const IMAGE_DOCS = "https://github.com/CongjianL/MicroRhodoDB/blob/main/server/README.md#local-identification-with-the-image";
const LOCAL_COMMAND = `mrdb-identify my_proteins.faa --release ${RELEASE_LABEL} -o verdicts.tsv --json verdicts.json`;
const MODE_BUTTON = "rounded-md border border-line bg-surface px-3 py-2 text-sm font-semibold text-ink hover:border-accent aria-pressed:border-accent aria-pressed:bg-accent-soft";
type Health = { state: "checking" } | { state: "ready"; response: IdentifyHealth } | { state: "unavailable"; reason: string };

export function IdentifySubmit({ initialFasta, draft }: { initialFasta: string; draft?: IdentifyDraft }) {
  const [health, setHealth] = useState<Health>({ state: "checking" });
  const [proteome, setProteome] = useState(false);
  useEffect(() => {
    function preventFileNavigation(event: DragEvent) {
      if (event.dataTransfer?.types.includes("Files")) event.preventDefault();
    }
    window.addEventListener("dragover", preventFileNavigation);
    window.addEventListener("drop", preventFileNavigation);
    return () => {
      window.removeEventListener("dragover", preventFileNavigation);
      window.removeEventListener("drop", preventFileNavigation);
    };
  }, []);
  useEffect(() => {
    if (!identifyApi || health.state !== "checking") return;
    const controller = new AbortController();
    Promise.all([identifyApi.health(controller.signal), loadManifest()]).then(([response, manifest]) => {
      if (controller.signal.aborted) return;
      // Check the same release manifest the verdict reader uses before sending any sequences.
      if (response.dataset_release !== manifest.dataset_release) {
        setHealth({
          state: "unavailable",
          reason: `The identification server uses MicroRhodoDB v${response.dataset_release}. This website serves v${manifest.dataset_release}.`,
        });
        return;
      }
      setHealth(response.accepting_jobs || response.proteome_limits?.accepting_jobs ? { state: "ready", response }
        : { state: "unavailable", reason: "The identification server is currently not accepting jobs." });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setHealth({
        state: "unavailable",
        reason: error instanceof IdentifyApiError ? error.message : "Could not verify the release this website serves.",
      });
    });
    return () => controller.abort();
  }, [health.state]);

  if (!identifyApi) return <LocalOptions note="Online submission is not available yet." />;
  if (health.state === "unavailable") {
    return (
      <LocalOptions note={health.reason} retry={() => setHealth({ state: "checking" })} />
    );
  }
  if (health.state === "checking") return <p role="status">Checking online submission availability…</p>;
  const { proteome_limits: limits, accepting_jobs: ready } = health.response;
  return <>
    {limits ? <div role="group" aria-label="Job type" className="flex flex-wrap gap-2">
      <button type="button" className={MODE_BUTTON}
        aria-pressed={!proteome} onClick={() => setProteome(false)}>Sequences</button>
      <button type="button" className={MODE_BUTTON}
        aria-pressed={proteome} onClick={() => setProteome(true)}>Proteome scan</button>
    </div> : null}
    {proteome && limits
      ? limits.accepting_jobs ? <ProteomeSubmit api={identifyApi} limits={limits} />
        : <LocalOptions note="The server is currently unable to accept proteome scans." retry={() => setHealth({ state: "checking" })} />
      : ready ? <SubmissionForm api={identifyApi} health={health.response} initialFasta={initialFasta} draft={draft} />
        : <LocalOptions note="The server is currently unable to accept sequence jobs." retry={() => setHealth({ state: "checking" })} />}
  </>;
}

function LocalOptions({ note, retry }: { note: string; retry?: () => void }) {
  return (
    <section aria-labelledby="identify-local-options" className="card max-w-3xl space-y-3 p-4 text-sm">
      <h2 id="identify-local-options" className="text-base">Run identification locally</h2>
      <p role="status">{note}</p>
      <p><LocalIdentification /></p>
      <pre className="whitespace-pre-wrap break-words rounded border border-line bg-surface p-2 text-xs"><code>{LOCAL_COMMAND}</code></pre>
      <p>The repository also has instructions for building and running the <a href={IMAGE_DOCS}>identification container image</a>.</p>
      {retry ? <button type="button" className="btn btn-secondary" onClick={retry}>Check availability again</button> : null}
    </section>
  );
}

function SubmissionForm({ api, health, initialFasta, draft }: {
  api: NonNullable<typeof identifyApi>;
  health: IdentifyHealth;
  initialFasta: string;
  draft?: IdentifyDraft;
}) {
  const { fasta_limits: limits, reference_sets: sets } = health;
  const defaults = searchFields();
  if (sets && !(defaults.level in sets)) defaults.level = Object.keys(sets).sort().reverse()[0];
  const [fields, setFields] = useState(() => {
    const initial = draft?.search ? searchFields(draft.search) : defaults;
    return sets && !(initial.level in sets) ? { ...initial, level: defaults.level } : initial;
  });
  const [options, setOptions] = useState(draft?.options ?? DEFAULT_JOB_OPTIONS);
  const [name, setName] = useState(draft?.name ?? "");
  const [sequencesGone, setSequencesGone] = useState(draft?.sequencesGone ?? false);
  const [fasta, setFasta] = useState(initialFasta);
  const [attempted, setAttempted] = useState(false);
  const [fileError, setFileError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [reading, setReading] = useState(false);
  const [sending, setSending] = useState(false);
  const dragDepth = useRef(0);
  const [dragging, setDragging] = useState(false);
  const disabled = reading || sending;
  const submission = useRef<AbortController | null>(null);
  const inspected = useMemo(() => inspectFasta(fasta, limits), [fasta, limits]);
  const issue = "code" in inspected ? inspected : null;
  const summary = "queries" in inspected ? inspected : null;
  const suggestedName = summary ? defaultJobName(summary.firstId, summary.queries) : "";
  const inlineError = fileError || ((fasta || attempted) ? issue?.detail : undefined);
  useEffect(() => () => submission.current?.abort(), []);

  function updateFasta(text: string) {
    setFasta(text);
    setAttempted(false);
    setFileError("");
    setSubmitError("");
    if (text) setSequencesGone(false);
  }

  async function loadFile(file: File) {
    updateFasta("");
    if (limits && file.size > limits.max_bytes) {
      setFileError(fastaTooLarge(limits.max_bytes).detail);
      return;
    }
    setReading(true);
    try {
      const text = decodeFasta(await file.arrayBuffer());
      if (text === null) setFileError("The FASTA file is not UTF-8 text.");
      else {
        setFasta(text);
        if (text) setSequencesGone(false);
        setAttempted(true);
      }
    } catch {
      setFileError("The FASTA file could not be read.");
    } finally {
      setReading(false);
    }
  }

  async function submit() {
    setAttempted(true);
    if (!summary || fileError || reading || submission.current) return;
    const controller = new AbortController();
    submission.current = controller;
    setSending(true);
    setSubmitError("");
    try {
      const { tm, nearest, ...search } = submissionSettings(options, fields);
      const job = await api.submit(fasta, controller.signal, { ...search, tm, nearest });
      const created = job.submitted ?? new Date().toISOString();
      identifyJobs.add({
        id: job.id, name: name.trim() || suggestedName, created,
        expires: job.expires ?? new Date(Date.parse(created) + 7 * DAY_MS).toISOString(),
        queries: job.queries ?? summary.queries, options, search, status: "queued",
      });
      if (!controller.signal.aborted) pushHash(href.identifyJobs());
    } catch (error) {
      if (!controller.signal.aborted) setSubmitError(errorMessage(error));
    } finally {
      submission.current = null;
      if (!controller.signal.aborted) setSending(false);
    }
  }

  return (
    <form className="space-y-5" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <section aria-labelledby="identify-sequences" className="card space-y-3 p-4 sm:p-5">
        <h2 id="identify-sequences" className="text-lg">Sequences</h2>
        {sequencesGone ? <p role="status" className="text-sm text-ink-2">The sequences are gone. Add FASTA sequences to resubmit this job.</p> : null}
        <fieldset disabled={disabled} className={`min-w-0 space-y-3 rounded-md border-2 border-dashed p-3 ${dragging ? "border-accent bg-accent-soft" : "border-line bg-canvas"}`}
          data-testid="identify-dropzone"
          onDragEnter={(event) => {
            if (disabled || !event.dataTransfer.types.includes("Files")) return;
            event.preventDefault();
            dragDepth.current++;
            setDragging(true);
          }}
          onDragOver={(event) => {
            if (disabled || !event.dataTransfer.types.includes("Files")) return;
            event.preventDefault();
            setDragging(true);
          }}
          onDragLeave={(event) => {
            if (!event.dataTransfer.types.includes("Files")) return;
            dragDepth.current = Math.max(0, dragDepth.current - 1);
            if (!dragDepth.current) setDragging(false);
          }}
          onDrop={(event) => {
            const transfer = event.dataTransfer;
            if (!transfer.types.includes("Files")) return;
            event.preventDefault();
            dragDepth.current = 0;
            setDragging(false);
            if (disabled) return;
            if (transfer.files.length > 1) {
              setFileError("Drop one FASTA file at a time.");
            } else if (!transfer.files.length || Array.from(transfer.items).some((item) => item.webkitGetAsEntry?.()?.isDirectory)) {
              setFileError("Drop a FASTA file here.");
            } else {
              void loadFile(transfer.files[0]);
            }
          }}>
          <div>
            <label htmlFor="identify-fasta" className="font-medium">Protein FASTA</label>
            <p id="identify-fasta-help" aria-live="polite" className="mt-1 text-sm text-ink-2">
              {dragging ? "Drop a FASTA file to load it" : "Paste sequences, choose a file, or drag a FASTA file here."}
            </p>
            <textarea id="identify-fasta" rows={8} className="field mt-2 w-full font-mono text-sm"
              value={fasta} onChange={(event) => updateFasta(event.target.value)} spellCheck={false} autoComplete="off" autoCapitalize="off"
              aria-invalid={!!inlineError} aria-describedby="identify-fasta-help identify-fasta-limits identify-fasta-error" />
            <p id="identify-fasta-error" aria-live="polite" className="text-sm text-danger">{inlineError}</p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <label className="btn btn-secondary relative cursor-pointer focus-within:outline-2 focus-within:outline-accent">
              Choose FASTA file
              <input type="file" accept=".fa,.faa,.fasta,.txt" className="absolute inset-0 w-full cursor-pointer opacity-0"
                onChange={(event) => {
                  const file = event.currentTarget.files?.[0];
                  event.currentTarget.value = "";
                  if (file) void loadFile(file);
                }} />
            </label>
            <button type="button" className="btn btn-secondary" onClick={() => updateFasta(EXAMPLE)}>Load example</button>
            <button type="button" className="btn border-transparent text-accent hover:underline" onClick={() => updateFasta("")}>Clear</button>
            <p aria-live="polite" className="text-sm font-semibold text-teal sm:ml-auto">
              {summary && !fileError ? `${summary.queries.toLocaleString("en-US")} ${summary.queries === 1 ? "sequence" : "sequences"} · ${summary.residues.toLocaleString("en-US")} ${summary.residues === 1 ? "residue" : "residues"}` : null}
            </p>
          </div>
          <p id="identify-fasta-limits" className="text-sm text-ink-2">
            {limits ? `Up to ${limits.max_sequences.toLocaleString("en-US")} sequences, ${limits.min_length.toLocaleString("en-US")}–${limits.max_length.toLocaleString("en-US")} amino acids each, and ${limits.max_bytes.toLocaleString("en-US")} bytes total. ` : ""}
            Use the local option below for larger batches.
          </p>
        </fieldset>
        <div className="max-w-md">
          <label htmlFor="identify-name" className="field-label">Job name</label>
          <p id="identify-name-help" className="mb-1 text-sm text-ink-2">Optional. Shown on Your jobs and kept in this browser.</p>
          <input id="identify-name" className="field" maxLength={80} value={name} placeholder={suggestedName || undefined}
            aria-describedby="identify-name-help" disabled={disabled} onChange={(event) => setName(event.target.value)} />
        </div>
      </section>
      <IdentifyAnalyses health={health} options={options} fields={fields} disabled={disabled} onOptions={setOptions} onFields={setFields} />
      <Callout tone="info" title="Before you submit">
        <p>Your sequences are sent to a server in the United States. Do not submit confidential or unpublished sequences.{" "}
          <LocalIdentification /></p>
        <p className="mt-2">Queries and verdicts are deleted 7 days after submission. Anyone with the result link can read the verdicts until then.</p>
      </Callout>
      {submitError ? <p role="alert" className="text-sm">{submitError}</p> : null}
      <div className="flex flex-wrap items-center gap-3">
        <button type="submit" className="btn btn-primary" disabled={disabled}>{sending ? "Submitting…" : "Run identification"}</button>
        <button type="button" className="btn btn-secondary" disabled={disabled} onClick={() => {
          updateFasta("");
          setName("");
          setOptions(DEFAULT_JOB_OPTIONS);
          setFields(defaults);
          setSequencesGone(false);
        }}>Reset</button>
        <p className="text-sm text-ink-2">You can follow the job on Your jobs.</p>
      </div>
    </form>
  );
}

function errorMessage(error: unknown): string {
  return error instanceof IdentifyApiError ? error.message : "Online identification is unavailable. Try again later.";
}
