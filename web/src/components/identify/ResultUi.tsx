import { useState, type ReactNode } from "react";
import { href } from "../../app/routes";
import type { Detection, NearestSearch, VerdictFile } from "../../data/identifyTypes";
import { referenceSetLabel } from "../../data/downloadCatalog";
import { copyText } from "../../features/entry/ui";
import { fmtInt } from "../../lib/format";
import { DETECTION_LABELS, PAGE_SIZE, STATE_LABELS, type StepState } from "../../lib/identifyResults";
import { Callout } from "../common";

export const BUTTON = "btn btn-secondary btn-sm";
export const UNAVAILABLE = "Not available";
export const percent = (fraction: number) => `${(fraction * 100).toFixed(1)}%`;
export const scientific = (value: number) => value !== 0 && value < 0.001 ? value.toExponential() : String(value);
export const functionLabel = (value: string) => value.charAt(0).toUpperCase() + value.slice(1).replaceAll("_", " ");

export const stateClasses: Record<StepState, string> = {
  passed: "border-teal/40 bg-teal-soft text-teal-strong",
  warning: "badge-warn",
  failed: "badge-rejected",
  not_applicable: "badge-neutral text-ink-2",
  not_run: "badge-neutral text-ink-2",
  unavailable: "badge-neutral text-ink-2",
};

const stateIcons: Record<StepState, string> = {
  passed: "✓", warning: "!", failed: "×", not_applicable: "–", not_run: "–", unavailable: "–",
};

export function StepIcon({ state }: { state: StepState }) {
  return <span aria-hidden="true" className="font-bold">{stateIcons[state]}</span>;
}

const verdictClasses: Record<Detection, string> = {
  type_I_rhodopsin: stateClasses.passed,
  heliorhodopsin: "badge-info",
  rhodopsin_like_not_type_I: "badge-boundary",
  not_a_rhodopsin: "badge-neutral",
};

export function StepChip({ state }: { state: StepState }) {
  return <span className={`badge ${stateClasses[state]}`}><StepIcon state={state} />{STATE_LABELS[state]}</span>;
}

const compactStates: Partial<Record<StepState, string>> = {
  not_applicable: "N/A",
  not_run: "Not run",
  unavailable: "",
};

export function StepValue({ state, value, link }: { state: StepState; value?: string | number | null; link?: string }) {
  const className = `badge ${stateClasses[state]}`;
  const compact = compactStates[state];
  if (compact !== undefined) return <span className={className}>
    <StepIcon state={state} /><span className="sr-only">{STATE_LABELS[state]}</span><span aria-hidden="true">{compact}</span>
  </span>;
  const text = <><StepIcon state={state} /><span className="sr-only">{STATE_LABELS[state]}: </span>{value ?? (state === "failed" ? "Absent" : "None")}</>;
  return link ? <a href={link} className={`${className} font-mono underline`}>{text}</a>
    : <span className={`${className} whitespace-normal`}>{text}</span>;
}

export function VerdictChip({ detection }: { detection: Detection }) {
  return <span className={`badge whitespace-normal ${verdictClasses[detection]}`}>{DETECTION_LABELS[detection]}</span>;
}

export function CladeLink({ clade, subclade }: { clade: string; subclade?: string | null }) {
  return <a href={href.clade(subclade ?? clade)} className="font-mono underline">{subclade ?? clade}</a>;
}

export function RecordLink({ accession }: { accession: string }) {
  return <a href={href.record(accession)} className="font-mono underline">{accession}</a>;
}

export function ScrollTable({ label, children, className = "" }: { label: string; children: ReactNode; className?: string }) {
  return <div className="relative min-w-0 overflow-x-auto rounded-lg border border-line bg-surface" tabIndex={0}
    role="region" aria-label={`${label} table scroll area`}>
    <table aria-label={label} className={`data-table [&_tbody_th]:static [&_tbody_th]:bg-surface [&_tbody_th]:align-top [&_tbody_th]:font-medium [&_tbody_th]:whitespace-normal ${className}`}>{children}</table>
  </div>;
}

export function pageRange(total: number, requested: number) {
  const pages = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const page = Math.min(requested, pages);
  const start = (page - 1) * PAGE_SIZE;
  return { pages, page, start, end: Math.min(start + PAGE_SIZE, total) };
}

export function Pagination({ label, page, pages, getHref }: {
  label: string; page: number; pages: number; getHref: (page: number) => string;
}) {
  if (pages <= 1) return null;
  return <nav aria-label={label} className="flex flex-wrap items-center justify-end gap-3 text-sm">
    {page > 1 ? <a className={BUTTON} href={getHref(page - 1)}>Previous</a> : <button type="button" className={BUTTON} disabled>Previous</button>}
    <span>Page {fmtInt(page)} of {fmtInt(pages)}</span>
    {page < pages ? <a className={BUTTON} href={getHref(page + 1)}>Next</a> : <button type="button" className={BUTTON} disabled>Next</button>}
  </nav>;
}

export function FilterField({ label, children }: { label: string; children: ReactNode }) {
  return <label className="grid gap-1 text-sm font-medium">{label}{children}</label>;
}

export function HintCaveat({ file }: { file: VerdictFile }) {
  return <Callout tone="info" title="A function hint is a hypothesis" testId="identify-hint-caveat">
    The hint is the function of the nearest experimentally characterised (E1) record in the query’s clade, given only when
    their helix-C motifs match{file.schema_version === "1.3.0"
      ? ", and only to a Type-I member: a query identical to a member record, or one that meets the member criteria (score, retinal lysine, complete core)"
      : ""}. E1–E5 describe release records.
    {file.detection_threshold != null && file.member_threshold != null
      ? ` Detection uses the gated ${file.detection_threshold.toFixed(2)} score threshold. The release-member level is ${file.member_threshold.toFixed(2)}.`
      : null} See <a href={href.section("help")}>Help</a>.
  </Callout>;
}

export function nearestSettings(search: NearestSearch) {
  return `${referenceSetLabel(search.reference_set)} (${fmtInt(search.reference_set_size)} records) · up to ${search.max_nearest} per query · E-value ≤ ${scientific(search.evalue)} · ${search.min_identity === null ? "any identity" : `identity ≥ ${search.min_identity}%`}`;
}

export function CopyAction({ label, text, copied, fallbackLabel }: {
  label: string; text: () => string; copied: string; fallbackLabel: string;
}) {
  const [status, setStatus] = useState("");
  const [fallback, setFallback] = useState("");
  return <>
    <button type="button" className={BUTTON} onClick={async () => {
      const content = text();
      const success = await copyText(content);
      setFallback(success ? "" : content);
      setStatus(success ? copied : `Select and copy the ${fallbackLabel.toLowerCase()}.`);
    }}>{label}</button>
    <span aria-live="polite" className={status ? "text-sm text-ink-2" : "sr-only"}>{status}</span>
    {fallback ? <input aria-label={fallbackLabel} className="field" value={fallback} readOnly onFocus={(e) => e.currentTarget.select()} /> : null}
  </>;
}
