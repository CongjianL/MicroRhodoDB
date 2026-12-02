/**
 * Identify (#/identify): shows a verdict file written by mrdb-identify --json (schema
 * web/src/data/schemas/identify-verdict.schema.json). The file is read with FileReader in the browser and never sent
 * anywhere; the site has no server. Only files made against the release this site serves are shown
 * (lib/identify.ts). Terms: GLOSSARY.md; rules: docs/adr/0001-identification-reads-a-frozen-release.md.
 */
import { useState } from "react";
import { href } from "../app/routes";
import { Callout, PageTitle } from "../components/common";
import { TableRegion } from "../components/Paged";
import { ErrorState, LoadingSkeleton } from "../components/States";
import { loadManifest, useResource } from "../data/loaders";
import type { HintNote, PlacementFlag, Verdict, VerdictFile } from "../data/identifyTypes";
import { parseVerdictFile, type ParseResult, type ServedRelease } from "../lib/identify";

/** The notebook at the tag of this package version (tests/test_identify_notebook.py keeps it current). */
const COLAB = "https://colab.research.google.com/github/CongjianL/MicroRhodoDB/blob/v1.7.1/notebooks/mrdb_identify_colab.ipynb";

const DETECTION: Record<Verdict["detection"], string> = {
  type_I_rhodopsin: "Type-I rhodopsin",
  heliorhodopsin: "Heliorhodopsin",
  rhodopsin_like_not_type_I: "Rhodopsin-like, not Type-I",
  not_a_rhodopsin: "Not a rhodopsin",
};
const PLACEMENT_FLAG: Record<Exclude<PlacementFlag, null>, string> = {
  heliorhodopsin_outgroup: "placed in the heliorhodopsin outgroup",
  long_pendant: "distant placement (pendant > 1.0)",
  not_placed: "could not be placed",
};
const HINT_NOTE: Record<Exclude<HintNote, null>, string> = {
  not_classified: "no hint: not classified",
  unassigned: "no hint: no clade",
  no_E1_in_clade: "no hint: no E1 record in the clade",
  motif_differs: "no hint: helix-C motif differs from the nearest E1 record",
};

export default function IdentifyPage() {
  const m = useResource(loadManifest);
  return (
    <div className="container-page pt-6">
      <PageTitle
        docTitle="Identify - MicroRhodoDB"
        lead="Read the verdicts for your own protein sequences: which family each belongs to, its clade and a function hint."
      >
        Identify
      </PageTitle>
      {m.state === "loading" ? <LoadingSkeleton /> : null}
      {m.state === "error" ? <ErrorState error={m.error} retry={m.retry} what="the release manifest" /> : null}
      {m.state === "ready" ? <Body served={{ dataset_release: m.data.dataset_release, sha256: m.data.source_db.sha256 }} /> : null}
    </div>
  );
}

function Body({ served }: { served: ServedRelease }) {
  const [result, setResult] = useState<ParseResult | null>(null);
  const [name, setName] = useState("");
  const onFile = (f: File | undefined) => {
    setResult(null);
    if (!f) return;
    setName(f.name);
    const reader = new FileReader();
    reader.onload = () => setResult(parseVerdictFile(String(reader.result ?? ""), served));
    reader.onerror = () => setResult({ ok: false, kind: "not_json", reason: "The file could not be read." });
    reader.readAsText(f);
  };
  return (
    <>
      <div className="mb-6 grid gap-4 lg:grid-cols-2">
        <div className="card p-4 text-sm">
          <h2 className="text-base">1. Make a verdict file</h2>
          <p className="mt-2">Identification runs the frozen scorer, HMMER, DIAMOND, MAFFT and EPA-ng, which do not run in a browser.
            Run it from the repository with the pinned environment, against release v{served.dataset_release}:</p>
          <pre className="mt-2 overflow-x-auto rounded bg-surface p-2 border border-line text-xs"><code>mrdb-identify my_proteins.faa -o verdicts.tsv --json verdicts.json</code></pre>
          <p className="mt-2">Or, without installing anything, run the{" "}
            <a href={COLAB} target="_blank" rel="noopener noreferrer" data-testid="identify-colab">Colab notebook</a>.
            Colab runs on Google's computers, so your sequences go there: do not use unpublished sequences you are not
            allowed to share.</p>
        </div>
        <div className="card p-4 text-sm">
          <h2 className="text-base">2. Open it here</h2>
          <label className="mt-2 block">Verdict file (<code>verdicts.json</code>)
            <input type="file" accept=".json,application/json" className="field mt-1 w-full" data-testid="identify-file"
              onChange={(e) => { onFile(e.target.files?.[0]); e.target.value = ""; }} />
          </label>
          <p className="mt-2 text-ink-2" data-testid="identify-privacy">The file is read in your browser and is not uploaded: this site has no server.</p>
        </div>
      </div>
      {result && !result.ok ? (
        <Callout tone="warn" title={`Cannot show ${name}`} testId="identify-refusal">{result.reason}</Callout>
      ) : null}
      {result && result.ok ? <Verdicts file={result.file} /> : null}
    </>
  );
}

function Verdicts({ file }: { file: VerdictFile }) {
  const t = file.tool;
  return (
    <>
      <dl className="mb-4 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-sm" data-testid="identify-provenance">
        <dt>Release</dt><dd>v{file.dataset_release} (database SHA-256 <code>{file.database_sha256.slice(0, 12)}…</code>)</dd>
        <dt>Made with</dt><dd>MicroRhodoDB package {t.package_version}{t.git_commit ? <> at commit <code>{t.git_commit.slice(0, 10)}</code>{t.git_dirty ? " (with uncommitted changes)" : ""}</> : ""}</dd>
        <dt>Queries</dt><dd>{file.verdicts.length}</dd>
      </dl>
      <div className="mb-4">
        <Callout tone="info" title="A function hint is a hypothesis" testId="identify-hint-caveat">
          The hint is the function of the nearest experimentally characterised (E1) record in the query's clade, given only when
          their helix-C motifs are equal. It is a hypothesis, not an evidence level: E1–E5 describe release records only.
          Detection uses the gated 0.70 score threshold; release membership needs 0.86. See <a href={href.section("help")}>Help</a>.
        </Callout>
      </div>
      <TableRegion label="Verdicts" testId="identify-table">
        <table className="data-table">
          <thead>
            <tr>
              <th scope="col">Query</th>
              <th scope="col">Detection</th>
              <th scope="col">Clade</th>
              <th scope="col">Function hint</th>
              <th scope="col">Identical release records</th>
            </tr>
          </thead>
          <tbody>{file.verdicts.map((v) => <Row key={v.query} v={v} />)}</tbody>
        </table>
      </TableRegion>
    </>
  );
}

function Row({ v }: { v: Verdict }) {
  return (
    <tr data-testid="identify-row">
      <th scope="row" className="!static !bg-transparent font-mono text-xs">{v.query}</th>
      <td>
        {DETECTION[v.detection]}
        <span className="block text-xs text-ink-2">score {v.membership_score.toFixed(4)}{v.meets_member_score ? " (≥ 0.86)" : ""}</span>
        {v.novel_family_hit ? <span className="block text-xs text-ink-2">family HMM: {v.novel_family_hit}</span> : null}
      </td>
      <td>
        {v.clade_id ? <a href={href.clade(v.clade_id)}>{v.clade_id}</a> : v.classification === "not_classified" ? "not classified" : "unassigned"}
        {v.subclade_id ? <span className="block text-xs">{v.subclade_id}</span> : null}
        {v.placement_flag ? <span className="block text-xs text-ink-2">{PLACEMENT_FLAG[v.placement_flag]}</span> : null}
      </td>
      <td>
        {v.function_hint ?? "—"}
        {v.hint_reference ? (
          <span className="block text-xs">nearest E1 <a href={href.record(v.hint_reference)}>{v.hint_reference}</a>
            {v.hint_identity !== null ? ` at ${(v.hint_identity * 100).toFixed(1)}% identity` : ""}</span>
        ) : null}
        {v.hint_note ? <span className="block text-xs text-ink-2">{HINT_NOTE[v.hint_note]}</span> : null}
        {v.helixC_motif ? <span className="block text-xs text-ink-2">helix-C motif {v.helixC_motif}{v.motif_class ? ` (${v.motif_class})` : ""}</span> : null}
      </td>
      <td>
        {v.identical_records.length === 0 ? "—" : v.identical_records.map((r) => (
          <span key={r.source_acc} className="block text-xs">
            <a href={href.record(r.mrdb_acc)}>{r.mrdb_acc}</a> {r.source_acc}: {r.membership_status}, {r.evidence_level}
            {r.func_class ? ` ${r.func_class}` : ""}
          </span>
        ))}
      </td>
    </tr>
  );
}
