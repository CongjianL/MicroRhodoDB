import { useEffect, useMemo, useRef, useState, type MouseEvent, type ReactNode } from "react";
import { pushHash } from "../app/navigation";
import { href } from "../app/routes";
import { Callout } from "../components/common";
import { loadManifest } from "../data/loaders";
import { RELEASE_LABEL } from "../data/release";
import { checkFasta, decodeFasta, fastaTooLarge, type FastaLimits } from "../lib/identifyFasta";
import { rememberIdentifyJob } from "../lib/identifyHandoff";
import { IdentifyApiError, identifyApi } from "../lib/identifyServer";

// Bacteriorhodopsin and ubiquitin from tests/data/identify/queries.faa.
const EXAMPLE = `>P02945 bacteriorhodopsin
MLELLPTAVEGVSQAQITGRPEWIWLALGTALMGLGTLYFLVKGMGVSDPDAKKFYAITTLVPAIAFTMYLSMLLGYGLTMVPFGGEQNPIYWARYADWLFTTPLLLLDLALLVDADQGTILALVGADGIMIGTGLVGALTKVYSYRFVWWAISTAAMLYILYVLFFGFTSKAESMRPEVASTFKVLRNVTVVLWSAYPVVWLIGSEGAGIVPLNIETLLFMVLDVSAKVGFGLILLRSRAIFGEAEAPEPSAGDGAAATSD
>ubiquitin
MQIFVKTLTGKTITLEVEPSDTIENVKAKIQDKEGIPPDQQRLIFAGKQLEDGRTLSDYNIQKESTLHLVLRLRGG
`;

const INSTALL_DOCS = "https://github.com/CongjianL/MicroRhodoDB#identify-your-own-sequences";
const IMAGE_DOCS = "https://github.com/CongjianL/MicroRhodoDB/blob/main/server/README.md#local-identification-with-the-image";
const LOCAL_COMMAND = `mrdb-identify my_proteins.faa --release ${RELEASE_LABEL} -o verdicts.tsv --json verdicts.json`;
type Health = { state: "checking" } | { state: "ready"; limits: FastaLimits | null } | { state: "unavailable"; reason: string };

export function IdentifySubmit({ initialFasta, localHref, openLocal }: {
  initialFasta: string;
  localHref: string;
  openLocal: (event: MouseEvent<HTMLAnchorElement>) => void;
}) {
  const [health, setHealth] = useState<Health>({ state: "checking" });
  const [healthAttempt, setHealthAttempt] = useState(0);
  const localLink = <a href={localHref} onClick={openLocal}>Open local results</a>;
  useEffect(() => {
    if (!identifyApi) return;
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
      setHealth(response.accepting_jobs ? { state: "ready", limits: response.fasta_limits }
        : { state: "unavailable", reason: "The identification server is currently not accepting jobs." });
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) setHealth({
        state: "unavailable",
        reason: error instanceof IdentifyApiError ? error.message : "Could not verify the release this website serves.",
      });
    });
    return () => controller.abort();
  }, [healthAttempt]);

  if (!identifyApi) return <LocalOptions note="Online submission is not available yet." localLink={localLink} />;
  if (health.state === "unavailable") {
    return (
      <>
        <LocalOptions note={health.reason} localLink={localLink} retry={() => {
          setHealth({ state: "checking" });
          setHealthAttempt((n) => n + 1);
        }} />
        <ExistingJobLink />
      </>
    );
  }
  if (health.state === "checking") return <p role="status">Checking online submission availability…</p>;
  return (
    <>
      <SubmissionForm api={identifyApi} limits={health.limits} initialFasta={initialFasta} localLink={localLink} />
      <ExistingJobLink />
    </>
  );
}

function ExistingJobLink() {
  return <p className="mt-4"><a href={href.identifyJob()}>Open an identification job</a></p>;
}

function LocalOptions({ note, localLink, retry }: { note: string; localLink: ReactNode; retry?: () => void }) {
  return (
    <section aria-labelledby="identify-local-options" className="card max-w-3xl space-y-3 p-4 text-sm">
      <h2 id="identify-local-options" className="text-base">Run identification locally</h2>
      <p role="status">{note}</p>
      <p>Follow the <a href={INSTALL_DOCS}>installation instructions</a> to set up <code>mrdb-identify</code>.</p>
      <pre className="whitespace-pre-wrap break-words rounded border border-line bg-surface p-2 text-xs"><code>{LOCAL_COMMAND}</code></pre>
      <p>The repository also has instructions for building and running the <a href={IMAGE_DOCS}>identification container image</a>.</p>
      <p>Then choose {localLink} and select <code>verdicts.json</code>.</p>
      {retry ? <button type="button" className="btn btn-secondary" onClick={retry}>Check availability again</button> : null}
    </section>
  );
}

function SubmissionForm({ api, limits, initialFasta, localLink }: {
  api: NonNullable<typeof identifyApi>;
  limits: FastaLimits | null;
  initialFasta: string;
  localLink: ReactNode;
}) {
  const [fasta, setFasta] = useState(initialFasta);
  const [attempted, setAttempted] = useState(false);
  const [fileError, setFileError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [reading, setReading] = useState(false);
  const [sending, setSending] = useState(false);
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
      const { id } = await api.submit(fasta, controller.signal);
      if (!controller.signal.aborted) {
        rememberIdentifyJob(id);
        pushHash(href.identifyJob());
      }
    } catch (error) {
      if (!controller.signal.aborted) setSubmitError(errorMessage(error));
    } finally {
      submission.current = null;
      if (!controller.signal.aborted) setSending(false);
    }
  }

  return (
    <form className="card max-w-3xl space-y-4 p-4" onSubmit={(event) => { event.preventDefault(); void submit(); }}>
      <fieldset disabled={reading || sending} className="space-y-3">
        <div>
          <label htmlFor="identify-fasta" className="font-medium">Protein FASTA</label>
          <p id="identify-fasta-limits" className="mt-1 text-sm text-ink-2">
            {limits ? `Up to ${limits.max_sequences.toLocaleString("en-US")} sequences, ${limits.min_length.toLocaleString("en-US")}–${limits.max_length.toLocaleString("en-US")} amino acids each, and ${limits.max_bytes.toLocaleString("en-US")} bytes total.`
              : "For larger batches, use the local option."}
          </p>
          <textarea id="identify-fasta" rows={8} className="field mt-2 w-full font-mono text-sm"
            value={fasta} onChange={(event) => updateFasta(event.target.value)} spellCheck={false} autoComplete="off" autoCapitalize="off"
            aria-invalid={!!inlineError} aria-describedby="identify-fasta-limits identify-fasta-error" />
          <p id="identify-fasta-error" aria-live="polite" className="text-sm">{inlineError}</p>
        </div>
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-sm">Upload a FASTA file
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
      <Callout tone="info" title="Before you submit">
        <p>Your sequences are sent to a server in the United States. Do not submit confidential or unpublished sequences.
          Run identification on your own computer and choose {localLink} instead.</p>
        <p className="mt-2">Queries and verdicts are deleted 7 days after submission. Anyone with the job ID can read the verdicts until then.</p>
      </Callout>
      {submitError ? <p role="alert" className="text-sm">{submitError}</p> : null}
      <button type="submit" className="btn btn-primary" disabled={reading || sending}>{sending ? "Submitting…" : "Submit"}</button>
    </form>
  );
}

function errorMessage(error: unknown): string {
  return error instanceof IdentifyApiError ? error.message : "Online identification is unavailable. Try again later.";
}
