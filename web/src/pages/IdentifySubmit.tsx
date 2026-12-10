import { useEffect, useMemo, useRef, useState } from "react";
import { pushHash } from "../app/navigation";
import { href } from "../app/routes";
import { LocalIdentification } from "../components/LocalIdentification";
import { Callout } from "../components/common";
import { referenceSetLabel } from "../data/downloadCatalog";
import { loadManifest } from "../data/loaders";
import { RELEASE_LABEL } from "../data/release";
import { checkFasta, decodeFasta, fastaTooLarge, type FastaLimits } from "../lib/identifyFasta";
import { IdentifyApiError, identifyApi } from "../lib/identifyServer";

// Bacteriorhodopsin and ubiquitin from tests/data/identify/queries.faa.
const EXAMPLE = `>P02945 bacteriorhodopsin
MLELLPTAVEGVSQAQITGRPEWIWLALGTALMGLGTLYFLVKGMGVSDPDAKKFYAITTLVPAIAFTMYLSMLLGYGLTMVPFGGEQNPIYWARYADWLFTTPLLLLDLALLVDADQGTILALVGADGIMIGTGLVGALTKVYSYRFVWWAISTAAMLYILYVLFFGFTSKAESMRPEVASTFKVLRNVTVVLWSAYPVVWLIGSEGAGIVPLNIETLLFMVLDVSAKVGFGLILLRSRAIFGEAEAPEPSAGDGAAATSD
>ubiquitin
MQIFVKTLTGKTITLEVEPSDTIENVKAKIQDKEGIPPDQQRLIFAGKQLEDGRTLSDYNIQKESTLHLVLRLRGG
`;

const IMAGE_DOCS = "https://github.com/CongjianL/MicroRhodoDB/blob/main/server/README.md#local-identification-with-the-image";
const LOCAL_COMMAND = `mrdb-identify my_proteins.faa --release ${RELEASE_LABEL} -o verdicts.tsv --json verdicts.json`;
type Health = { state: "checking" } | { state: "ready"; limits: FastaLimits | null; sets?: Record<string, number> } | { state: "unavailable"; reason: string };

export function IdentifySubmit({ initialFasta }: { initialFasta: string }) {
  const [health, setHealth] = useState<Health>({ state: "checking" });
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
      setHealth(response.accepting_jobs ? { state: "ready", limits: response.fasta_limits, sets: response.reference_sets }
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
  return <SubmissionForm api={identifyApi} limits={health.limits} sets={health.sets} initialFasta={initialFasta} />;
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

function SubmissionForm({ api, limits, sets, initialFasta }: {
  sets?: Record<string, number>;
  api: NonNullable<typeof identifyApi>;
  limits: FastaLimits | null;
  initialFasta: string;
}) {
  const [level, setLevel] = useState("E5");
  const [maximum, setMaximum] = useState("10");
  const [evalue, setEvalue] = useState("1e-5");
  const [identity, setIdentity] = useState("");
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
  const issue = useMemo(() => checkFasta(fasta, limits), [fasta, limits]);
  const inlineError = fileError || ((fasta || attempted) ? issue?.detail : undefined);
  useEffect(() => () => submission.current?.abort(), []);

  function updateFasta(text: string) {
    setFasta(text);
    setAttempted(false);
    setFileError("");
    setSubmitError("");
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
    if (issue || fileError || reading || submission.current) return;
    const controller = new AbortController();
    submission.current = controller;
    setSending(true);
    setSubmitError("");
    try {
      const { id } = await api.submit(fasta, controller.signal, sets ? {
        reference_set: level, max_nearest: Number(maximum), evalue: Number(evalue),
        min_identity: identity === "" ? null : Number(identity),
      } : undefined);
      if (!controller.signal.aborted) pushHash(href.identifyJob(id));
    } catch (error) {
      if (!controller.signal.aborted) setSubmitError(errorMessage(error));
    } finally {
      submission.current = null;
      if (!controller.signal.aborted) setSending(false);
    }
  }

  return (
    <form className="card max-w-3xl space-y-4 p-4" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <h2 className="text-lg">Submit sequences</h2>
      <fieldset disabled={disabled} className={`min-w-0 space-y-3 rounded-md border-2 border-dashed p-3 ${dragging ? "border-accent bg-accent-soft" : "border-line"}`}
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
          <p id="identify-fasta-limits" className="mt-1 text-sm text-ink-2">
            {limits ? `Up to ${limits.max_sequences.toLocaleString("en-US")} sequences, ${limits.min_length.toLocaleString("en-US")}–${limits.max_length.toLocaleString("en-US")} amino acids each, and ${limits.max_bytes.toLocaleString("en-US")} bytes total.`
              : "For larger batches, use the local option."}
          </p>
          <p id="identify-fasta-help" aria-live="polite" className="mt-1 text-sm font-medium">
            {dragging ? "Drop a FASTA file to load it" : "Paste sequences, choose a file, or drag a FASTA file here."}
          </p>
          <textarea id="identify-fasta" rows={8} className="field mt-2 w-full font-mono text-sm"
            value={fasta} onChange={(event) => updateFasta(event.target.value)} spellCheck={false} autoComplete="off" autoCapitalize="off"
            aria-invalid={!!inlineError} aria-describedby="identify-fasta-help identify-fasta-limits identify-fasta-error" />
          <p id="identify-fasta-error" aria-live="polite" className="text-sm">{inlineError}</p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="min-w-0 text-sm">Upload a FASTA file
            <input type="file" accept=".fa,.faa,.fasta,.txt" className="field mt-1 block max-w-full"
              onChange={(event) => {
                const file = event.currentTarget.files?.[0];
                event.currentTarget.value = "";
                if (file) void loadFile(file);
              }} />
          </label>
          <button type="button" className="btn btn-secondary" onClick={() => updateFasta(EXAMPLE)}>Load example</button>
        </div>
      </fieldset>
      {sets ? <fieldset disabled={disabled} className="space-y-3">
        <label className="block">Reference set
          <select className="field mt-1 block" value={level} onChange={e => setLevel(e.target.value)}>
            {Object.keys(sets).sort().map(k => <option value={k} key={k}>
              {referenceSetLabel(k)} ({sets[k].toLocaleString("en-US")} records)
            </option>)}
          </select>
        </label>
        {/* The browser cannot point at an invalid field inside a closed <details>, so open it first. */}
        <details onInvalidCapture={e => { e.currentTarget.open = true; }}>
          <summary className="cursor-pointer font-medium">Advanced</summary>
          <div className="mt-2 flex flex-wrap gap-3">
            <label>Max nearest records<input className="field block" type="number" min="1" max="50" step="1" required
              value={maximum} onChange={e => setMaximum(e.target.value)} /></label>
            <label>E-value<input className="field block" type="number" min="0" max="10" step="any" required
              value={evalue} onChange={e => {
                const v = e.target.value;
                e.target.setCustomValidity(v !== "" && Number(v) <= 0 ? "E-value must be greater than 0." : "");
                setEvalue(v);
              }} /></label>
            <label>Minimum identity (%)<input className="field block" type="number" min="0" max="100" step="any" placeholder="Any"
              value={identity} onChange={e => setIdentity(e.target.value)} /></label>
          </div>
        </details>
      </fieldset> : null}
      <Callout tone="info" title="Before you submit">
        <p>Your sequences are sent to a server in the United States. Do not submit confidential or unpublished sequences.{" "}
          <LocalIdentification /></p>
        <p className="mt-2">Queries and verdicts are deleted 7 days after submission. Anyone with the result link can read the verdicts until then.</p>
      </Callout>
      {submitError ? <p role="alert" className="text-sm">{submitError}</p> : null}
      <button type="submit" className="btn btn-primary" disabled={disabled}>{sending ? "Submitting…" : "Submit"}</button>
    </form>
  );
}

function errorMessage(error: unknown): string {
  return error instanceof IdentifyApiError ? error.message : "Online identification is unavailable. Try again later.";
}
