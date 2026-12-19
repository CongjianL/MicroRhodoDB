import { useEffect, useRef, type ReactNode } from "react";
import { referenceSetLabel } from "../data/downloadCatalog";
import type { IdentifyHealth, JobOptions } from "../lib/identifyServer";
import type { SearchFields } from "../lib/identifySubmission";

export function IdentifyAnalyses({ health, options, fields, disabled, onOptions, onFields }: {
  health: IdentifyHealth;
  options: JobOptions;
  fields: SearchFields;
  disabled: boolean;
  onOptions: (options: JobOptions) => void;
  onFields: (fields: SearchFields) => void;
}) {
  const { tools, models, thresholds, tm_max_queries, tm_max_length, reference_sets } = health;
  const pfam = models?.filter((model) => /^PF\d+\.\d+$/.test(model)) ?? [];
  const families = models?.filter((model) => !pfam.includes(model)) ?? [];
  const sets = reference_sets ? Object.keys(reference_sets).sort().reverse() : ["E5", "E4", "E3", "E2", "E1"];
  const version = (name: string, value?: string) => value ? `${name} ${value}` : name;
  const evalue = useRef<HTMLInputElement>(null);
  useEffect(() => {
    evalue.current?.setCustomValidity(fields.evalue !== "" && Number(fields.evalue) <= 0 ? "E-value must be greater than 0." : "");
  }, [fields.evalue]);
  const tmLimits = [
    tm_max_queries ? `First ${tm_max_queries.toLocaleString("en-US")} queries with a rhodopsin domain` : null,
    tm_max_length ? `domains of up to ${tm_max_length.toLocaleString("en-US")} residues each` : null,
  ].filter(Boolean);

  function toggle(key: keyof JobOptions, label: string) {
    return <label className="flex min-h-11 cursor-pointer items-center gap-2">
      <input type="checkbox" aria-label={label} className="size-4 accent-accent" checked={options[key]} disabled={disabled}
        onChange={(event) => onOptions({ ...options, [key]: event.currentTarget.checked })} />
      {options[key] ? "On" : "Off"}
    </label>;
  }

  return (
    <section aria-labelledby="identify-analyses" className="card space-y-3 p-4 sm:p-5">
      <h2 id="identify-analyses" className="text-lg">Analyses</h2>
      <p className="text-sm text-ink-2">
        Identification uses fixed settings for MicroRhodoDB v{health.dataset_release}. TM helices and nearest records are optional and never change a verdict.
      </p>
      <table role="table" aria-label="Analysis settings" className="w-full text-left text-sm max-md:block">
        <thead role="rowgroup" className="border-b border-line bg-subtle text-ink-2 max-md:sr-only">
          <tr role="row">
            <th role="columnheader" scope="col" className="w-[12%] p-2.5">Run</th>
            <th role="columnheader" scope="col" className="w-[24%] p-2.5">Analysis</th>
            <th role="columnheader" scope="col" className="w-[23%] p-2.5">Tool</th>
            <th role="columnheader" scope="col" className="p-2.5">Parameters</th>
          </tr>
        </thead>
        <tbody role="rowgroup" className="divide-y divide-line max-md:block">
          <Analysis name="Rhodopsin domain and membership score" tool={<>
            {version("HMMER", tools?.hmmer)} <span className="text-ink-2">hmmsearch</span>
            {models?.length ? <div className="text-ink-2">
              {[pfam.join(", "), families.length ? `${families.length} family HMM${families.length === 1 ? "" : "s"}` : ""].filter(Boolean).join(" + ")}
              {families.length ? <div className="text-xs">{families.join(", ")}</div> : null}
            </div> : null}
          </>}>
            {thresholds ? `Detection at score ≥ ${thresholds.detection.toFixed(2)} · release-member level at ≥ ${thresholds.member.toFixed(2)}` : "Rhodopsin domain and release score thresholds"}
          </Analysis>
          <Analysis name="Clade placement" tool={`${version("MAFFT", tools?.mafft)} + ${version("EPA-ng", tools?.epa_ng)}`}>
            Reference tree of release v{health.dataset_release} · clade and likelihood weight ratio (LWR)
          </Analysis>
          <Analysis name="Retinal lysine and helix-C motif" tool="MicroRhodoDB rules">
            Lysine at bacteriorhodopsin position 216 · motif at positions 85, 89 and 96 · from release 2.1, a heliorhodopsin's
            lysine at PF18761 match state 230
          </Analysis>
          <Analysis name="Function hint" tool="MicroRhodoDB rules">
            Function of the nearest experimentally characterised (E1) record in the same clade, when the motifs match
          </Analysis>
          <Analysis name="TM helices" run={toggle("tm", "TM helices")} tool={tools?.tm_predictor ?? "TMbed"}>
            {tmLimits.length ? `${tmLimits.join(", ")}. ` : ""}7 helices expected.
          </Analysis>
          <Analysis name="Nearest records" run={toggle("nearest", "Nearest records")} tool={<>
            {version("DIAMOND", tools?.diamond)} <span className="text-ink-2">blastp</span>
          </>}>
            <fieldset aria-label="Nearest record parameters" disabled={disabled || !options.nearest}
              className="grid min-w-0 grid-cols-2 gap-2 text-ink disabled:opacity-65">
              <label className="col-span-2">Reference set
                <select className="field mt-1" value={fields.level} onChange={e => onFields({ ...fields, level: e.target.value })}>
                  {sets.map((key) => <option value={key} key={key}>
                    {referenceSetLabel(key)}{reference_sets ? ` (${reference_sets[key].toLocaleString("en-US")} records)` : ""}
                  </option>)}
                </select>
              </label>
              <label>Max nearest records
                <input className="field mt-1" type="number" min="1" max="50" step="1" required
                  value={fields.maximum} onChange={e => onFields({ ...fields, maximum: e.target.value })} />
              </label>
              <label>E-value ≤
                <input ref={evalue} className="field mt-1" type="number" min="0" max="10" step="any" required
                  value={fields.evalue} onChange={e => onFields({ ...fields, evalue: e.target.value })} />
              </label>
              <label>Minimum identity (%)
                <input className="field mt-1" type="number" min="0" max="100" step="any" placeholder="Any"
                  value={fields.identity} onChange={e => onFields({ ...fields, identity: e.target.value })} />
              </label>
            </fieldset>
          </Analysis>
        </tbody>
      </table>
    </section>
  );
}

function Analysis({ name, tool, run, children }: { name: string; tool: ReactNode; run?: ReactNode; children: ReactNode }) {
  return (
    <tr role="row" className="align-top max-md:grid max-md:grid-cols-[4.5rem_minmax(0,1fr)] max-md:items-center max-md:gap-y-1 max-md:py-3">
      <td role="cell" className={run ? "md:px-2.5" : "md:p-2.5"}>{run ?? <span className="inline-flex items-center gap-1.5 text-ink-2">
        <svg aria-hidden="true" width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <rect x="5" y="11" width="14" height="10" rx="2" /><path d="M8 11V7a4 4 0 0 1 8 0v4" />
        </svg>
        Always
      </span>}</td>
      <th role="rowheader" scope="row" className="font-semibold md:p-2.5">{name}</th>
      <td role="cell" className="max-md:col-span-2 md:p-2.5">{tool}</td>
      <td role="cell" className="text-ink-2 max-md:col-span-2 md:p-2.5">{children}</td>
    </tr>
  );
}
