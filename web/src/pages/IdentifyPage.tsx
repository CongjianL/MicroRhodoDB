/**
 * Identify (#/identify): submit protein queries online or open a local verdict file from mrdb-identify --json.
 * The local file stays in the browser. Both paths show verdicts for the release this site serves.
 * See GLOSSARY.md and ADRs 0001 and 0002.
 */
import { useRef, useState, type MouseEvent } from "react";
import { pushHash } from "../app/navigation";
import { href } from "../app/routes";
import { Callout, PageTitle } from "../components/common";
import { IdentifyVerdicts } from "../components/IdentifyVerdicts";
import { ErrorState, LoadingSkeleton } from "../components/States";
import { loadManifest, useResource } from "../data/loaders";
import { parseVerdictFile, type ParseResult, type ServedRelease } from "../lib/identify";
import { IdentifySubmit } from "./IdentifySubmit";

/** The notebook at the tag of this package version (tests/test_identify_notebook.py keeps it current). */
const COLAB = "https://colab.research.google.com/github/CongjianL/MicroRhodoDB/blob/v1.7.1/notebooks/mrdb_identify_colab.ipynb";

const TABS = ["submit", "local"] as const;
type Tab = (typeof TABS)[number];
const tabHref = (tab: Tab) => href.section("identify", tab === "local" ? "tab=local" : "");

export default function IdentifyPage({ params }: { params: URLSearchParams }) {
  const active: Tab = params.get("tab") === "local" ? "local" : "submit";
  const refs = useRef<Partial<Record<Tab, HTMLButtonElement | null>>>({});
  const selectTab = (tab: Tab) => {
    pushHash(tabHref(tab));
    refs.current[tab]?.focus();
  };
  const openLocal = (event: MouseEvent<HTMLAnchorElement>) => {
    if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    selectTab("local");
  };
  return (
    <div className="container-page pt-6">
      <PageTitle
        docTitle="Identify - MicroRhodoDB"
        lead="Submit protein sequences online or open local verdicts to see detection, clade and function hints."
      >
        Identify
      </PageTitle>
      <div role="tablist" aria-label="Identification options" className="mb-4 flex flex-wrap gap-2">
        {TABS.map((tab) => (
          <button key={tab} ref={(node) => { refs.current[tab] = node; }} type="button" role="tab"
            id={`identify-tab-${tab}`} aria-controls={`identify-panel-${tab}`} aria-selected={active === tab}
            tabIndex={active === tab ? 0 : -1} className={`btn ${active === tab ? "btn-primary" : "btn-secondary"}`}
            onClick={() => selectTab(tab)}
            onKeyDown={(event) => {
              let target: Tab;
              switch (event.key) {
                case "ArrowLeft":
                case "ArrowRight": target = tab === "submit" ? "local" : "submit"; break;
                case "Home": target = "submit"; break;
                case "End": target = "local"; break;
                default: return;
              }
              event.preventDefault();
              selectTab(target);
            }}>
            {tab === "submit" ? "Submit sequences" : "Open local results"}
          </button>
        ))}
      </div>
      <div role="tabpanel" id="identify-panel-submit" aria-labelledby="identify-tab-submit" hidden={active !== "submit"} tabIndex={0}>
        <IdentifySubmit localHref={tabHref("local")} openLocal={openLocal} />
      </div>
      <div role="tabpanel" id="identify-panel-local" aria-labelledby="identify-tab-local" hidden={active !== "local"} tabIndex={0}>
        <LocalResults />
      </div>
    </div>
  );
}

function LocalResults() {
  const m = useResource(loadManifest);
  if (m.state === "loading") return <LoadingSkeleton />;
  if (m.state === "error") return <ErrorState error={m.error} retry={m.retry} what="the release manifest" />;
  return <LocalVerdictFile served={{ dataset_release: m.data.dataset_release, sha256: m.data.source_db.sha256 }} />;
}

function LocalVerdictFile({ served }: { served: ServedRelease }) {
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
      <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-2">
        <div className="card p-4 text-sm">
          <h2 className="text-base">1. Make a verdict file</h2>
          <p className="mt-2">Identification runs the frozen scorer, HMMER, DIAMOND, MAFFT and EPA-ng, which do not run in a browser.
            Run it from the repository with the pinned environment, against release v{served.dataset_release}:</p>
          <pre className="mt-2 whitespace-pre-wrap break-words rounded bg-surface p-2 border border-line text-xs"><code>mrdb-identify my_proteins.faa -o verdicts.tsv --json verdicts.json</code></pre>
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
          <p className="mt-2 text-ink-2" data-testid="identify-privacy">Your local verdict file stays in your browser.</p>
        </div>
      </div>
      {result && !result.ok ? (
        <Callout tone="warn" title={`Cannot show ${name}`} testId="identify-refusal">{result.reason}</Callout>
      ) : null}
      {result && result.ok ? <IdentifyVerdicts file={result.file} /> : null}
    </>
  );
}
