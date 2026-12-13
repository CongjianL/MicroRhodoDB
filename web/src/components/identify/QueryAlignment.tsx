import { useEffect, useRef, useState, type RefObject } from "react";
import type { Verdict } from "../../data/identifyTypes";
import { downloadText } from "../../features/entry/ui";
import { IdentifyApiError } from "../../lib/identifyServer";
import { alignedFasta, regionWindow, residueNumbers, type AlignmentRow, type AlignmentWindow, type createQueryAlignmentResource } from "../../lib/queryAlignment";
import { BUTTON, percent } from "./ResultUi";
import { helixLetter } from "./SequenceFeatures";

export type AlignmentResource = ReturnType<typeof createQueryAlignmentResource>;
type Load = "idle" | "loading" | "ready" | "missing" | "error";
type Region = "motif" | "lysine" | "domain";
const SITE_STROKE = "#9a4507";
const RESIDUE_GROUPS = [
  { name: "Hydrophobic", residues: "AILMV", fill: "#e1eddd" },
  { name: "Aromatic", residues: "FWY", fill: "#e7e0f4" },
  { name: "Positive", residues: "KRH", fill: "#d7e8f8" },
  { name: "Negative", residues: "DE", fill: "#f8dedc" },
  { name: "Polar", residues: "STNQC", fill: "#d5eeeb" },
  { name: "Glycine", residues: "G", fill: "#f7e9c7" },
  { name: "Proline", residues: "P", fill: "#efdfef" },
];
const CELL = 16;
const LABEL = 158;
const ROW = 27;

function useAlignment(resource: AlignmentResource, enabled: boolean, section: RefObject<HTMLElement | null>) {
  const [visible, setVisible] = useState(false);
  const [load, setLoad] = useState<Load>("idle");
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    const node = section.current;
    if (!enabled || !node || visible) return;
    if (typeof IntersectionObserver === "undefined") {
      setVisible(true);
      return;
    }
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setVisible(true);
    }, { rootMargin: "250px" });
    observer.observe(node);
    return () => observer.disconnect();
  }, [enabled, section, visible]);
  useEffect(() => {
    if (!enabled || !visible || resource.blocks) return;
    let active = true;
    setLoad("loading");
    resource.load().then(() => {
      if (active) setLoad("ready");
    }).catch((error: unknown) => {
      if (active) setLoad(error instanceof IdentifyApiError && error.status === 404 ? "missing" : "error");
    });
    return () => { active = false; };
  }, [resource, enabled, visible, attempt]);
  return {
    load: visible && resource.blocks ? "ready" as const : load,
    retry() { setAttempt((n) => n + 1); },
  };
}

export function QueryAlignment({ resource, verdict, hasAlignment, alignmentNote, searched }: {
  resource: AlignmentResource; verdict: Verdict; hasAlignment: boolean; alignmentNote?: string; searched: boolean | undefined;
}) {
  const section = useRef<HTMLElement>(null);
  const ready = hasAlignment && Boolean(verdict.domain_model) && searched !== false;
  const { load, retry } = useAlignment(resource, ready, section);
  const rows = load === "ready" ? resource.blocks?.get(verdict.query) : undefined;
  let body;
  if (searched === false) body = "Query alignments are available when the nearest-record search runs.";
  else if (verdict.detection === "not_a_rhodopsin") body = "The query has no rhodopsin domain to align.";
  else if (alignmentNote) body = alignmentNote;
  else if (!ready) body = "This job predates query alignment reporting.";
  else if (load === "idle") body = "Scroll here to load the query alignment.";
  else if (load === "loading") body = "Loading query alignment…";
  else if (load === "missing" || load === "error") body = <>
    {load === "missing" ? "The query alignment file is unavailable for this job." : "The query alignment could not be loaded."}
    {" "}<button type="button" className={BUTTON} onClick={retry}>Retry</button>
  </>;
  else if (!rows?.length) body = "This job has no alignment for this query.";
  return <section ref={section} className="card space-y-3 p-4" aria-labelledby="query-alignment">
    <h3 id="query-alignment" className="text-lg">Query alignment</h3>
    {body ? <p role={ready && load === "loading" ? "status" : undefined} className="text-sm text-ink-2 wrap-anywhere">{body}</p>
      : rows ? <AlignmentView key={verdict.query} verdict={verdict} rows={rows} /> : null}
  </section>;
}

function AlignmentView({ verdict, rows }: { verdict: Verdict; rows: AlignmentRow[] }) {
  const svg = useRef<SVGSVGElement>(null);
  const scroll = useRef<HTMLDivElement>(null);
  const numbers = residueNumbers(rows[0]);
  const br = rows.find((row) => row.name === "bacteriorhodopsin");
  const brNumbers = br ? residueNumbers(br) : [];
  const motif = verdict.motif_positions ?? [];
  const lysine = verdict.retinal_lysine_position;
  const keyColumns = [85, 89, 96, 216].map((mature, i) => {
    const queryPosition = i === 3 ? lysine : motif[i];
    const column = queryPosition == null ? brNumbers.indexOf(mature + 13) : numbers.indexOf(queryPosition);
    if (column < 0) return null;
    const qNum = numbers[column];
    const brNum = brNumbers[column];
    const querySite = qNum == null ? "a query gap" : `query ${rows[0].sequence[column].toUpperCase()}${qNum}`;
    const referenceSite = br && brNum != null ? `BR ${br.sequence[column].toUpperCase()}${brNum - 13}` : null;
    return { column, motif: i < 3, description: referenceSite ? `${referenceSite} → ${querySite}` : querySite };
  }).filter((site) => site !== null);
  const segments = verdict.tm_segments ?? [];
  const motifSites = keyColumns.filter((site) => site.motif).map((site) => site.column);
  const lysineSites = keyColumns.filter((site) => !site.motif).map((site) => site.column);
  const motifWindow = regionWindow(numbers, motifSites, segments[2]);
  const lysineWindow = regionWindow(numbers, lysineSites, segments[6]);
  const [region, setRegion] = useState<Region>(() => motifWindow ? "motif" : lysineWindow ? "lysine" : "domain");
  const windows = { motif: motifWindow, lysine: lysineWindow, domain: { start: 0, end: numbers.length } };
  const window = windows[region] ?? windows.domain;
  const labels = {
    motif: motif.some((position) => position != null) ? "Helix C · motif" : "Helix C",
    lysine: lysine != null ? "Helix G · lysine" : "Helix G",
    domain: `Whole domain (${numbers.length} columns)`,
  };
  const shownSites = keyColumns.filter((site) => site.column >= window.start && site.column < window.end);
  const correspondences = shownSites.map((site) => site.description).join(" · ");
  const nearestCount = rows.length - 1 - Number(Boolean(br));
  return <>
    <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
      <p className="text-ink-2">{verdict.domain_model} domain · query{br ? ", bacteriorhodopsin" : ""}
        {nearestCount > 0 ? ` and ${nearestCount} nearest ${nearestCount === 1 ? "record" : "records"}` : ""}</p>
      <div className="flex flex-wrap gap-2">
        <button className={BUTTON} type="button" onClick={() => {
          if (svg.current) downloadText(`query-alignment-${region}.svg`, new XMLSerializer().serializeToString(svg.current), "image/svg+xml");
        }}>Download SVG</button>
        <button className={BUTTON} type="button"
          onClick={() => downloadText("query-alignment.faa", alignedFasta(verdict.query, rows))}>Aligned FASTA</button>
      </div>
    </div>
    <div className="flex flex-wrap items-center gap-2" role="group" aria-label="Alignment region">
      {(Object.keys(labels) as Region[]).map((key) => <button key={key} className={`${BUTTON} aria-pressed:border-accent aria-pressed:bg-accent-soft`}
        type="button" aria-pressed={region === key} disabled={!windows[key]} onClick={() => {
          setRegion(key);
          if (scroll.current) scroll.current.scrollLeft = 0;
        }}>{labels[key]}</button>)}
    </div>
    <p id="query-alignment-summary" className="sr-only" aria-live="polite">{labels[region]} shows {rows.length} rows and {window.end - window.start} columns
      {correspondences ? `, with key-site correspondences ${correspondences}` : ""}.</p>
    <div ref={scroll} role="region" aria-label="Query alignment scroll area" aria-describedby="query-alignment-summary"
      tabIndex={0} className="max-w-full overflow-x-auto rounded-lg border border-line bg-surface">
      <div aria-hidden="true">
        <AlignmentGraphic svg={svg} verdict={verdict} rows={rows} numbers={numbers} window={window}
          keys={new Set(shownSites.map((site) => site.column))} title={`${verdict.query} · ${labels[region]}`} />
      </div>
    </div>
    {correspondences ? <p aria-hidden="true" className="text-xs font-medium text-ink-2">{correspondences}</p> : null}
    <ul aria-label="Residue colour legend" className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-2">
      {RESIDUE_GROUPS.map((group) => <li key={group.name} className="flex items-center gap-1.5">
        <span aria-hidden="true" className="inline-block size-3 rounded-sm border border-line" style={{ background: group.fill }} />{group.name}
      </li>)}
      <li className="flex items-center gap-1.5">
        <span aria-hidden="true" className="inline-block size-3 rounded-sm border-2" style={{ borderColor: SITE_STROKE }} />Key site
      </li>
    </ul>
  </>;
}

function AlignmentGraphic({ svg, verdict, rows, numbers, window, keys, title }: {
  svg: RefObject<SVGSVGElement>; verdict: Verdict; rows: AlignmentRow[]; numbers: (number | null)[];
  window: AlignmentWindow; keys: Set<number>; title: string;
}) {
  const columns = numbers.slice(window.start, window.end).map((number, i) => ({ number, i: window.start + i, x: LABEL + i * CELL }));
  const width = LABEL + columns.length * CELL + 6;
  const height = 80 + rows.length * ROW;
  const hits = new Map(verdict.nearest_records?.map((record) => [record.mrdb_acc, record]));
  const segments = verdict.tm_segments ?? [];
  const inserts = columns.map(({ i }) => rows.some((row) => /[a-z.]/.test(row.sequence[i])));
  return <svg ref={svg} xmlns="http://www.w3.org/2000/svg" width={width} height={height} viewBox={`0 0 ${width} ${height}`}
    role="img" style={{ display: "block", maxWidth: "none" }} fontFamily="system-ui, sans-serif" fontSize="11" fill="#142238">
    <title>{title}</title>
    <rect width={width} height={height} fill="#ffffff" />
    <g fill="#526175">
      <text x="10" y="20">TM helices</text>
      <text x="10" y="41">Key sites</text>
      <text x="10" y="61">Query residue</text>
    </g>
    {segments.map(([start, end], i) => {
      const range = columns.filter(({ number }) => number != null && number >= start && number <= end);
      if (!range.length) return null;
      const x = range[0].x;
      const w = range[range.length - 1].x + CELL - x;
      return <g key={i}>
        <rect x={x} y="7" width={w} height="17" rx="3" fill="#d5eeeb" />
        <text x={x + w / 2} y="19" textAnchor="middle" fontWeight="700" fill="#055e59">{helixLetter(i)}</text>
      </g>;
    })}
    {columns.map(({ number, i, x }, index) => <g key={i}>
      {keys.has(i) ? <text x={x + CELL / 2} y="41" textAnchor="middle" fill={SITE_STROKE}>▼</text> : null}
      {number != null && (number % 10 === 0 || index === 0) ? <text x={x + CELL / 2} y="61" textAnchor="middle" fill="#526175">{number}</text> : null}
    </g>)}
    <line x1="0" x2={width} y1="66" y2="66" stroke="#dee5ec" />
    {rows.map((row, index) => {
      const hit = hits.get(row.name);
      const label = row.name === "query" ? verdict.query : row.name === "bacteriorhodopsin" ? "Bacteriorhodopsin" : row.name;
      const sub = row.name === "query" ? "Query" : row.name === "bacteriorhodopsin" ? "P02945" : hit ? `${hit.evidence_level} · ${percent(hit.identity)} identity` : "";
      const y = 70 + index * ROW;
      return <g key={row.name}>
        <text x="10" y={y + 10} fontWeight={index === 0 ? 700 : 500}>
          <title>{label}</title>{label.length > 23 ? `${label.slice(0, 22)}…` : label}
        </text>
        <text x="10" y={y + 22} fill="#526175" fontSize="10">{sub}</text>
        {columns.map(({ i, x }, at) => {
          const residue = row.sequence[i];
          const fill = RESIDUE_GROUPS.find((group) => group.residues.includes(residue.toUpperCase()))?.fill ?? "#f1f5f9";
          return <g key={i}>
            <rect x={x} y={y} width={CELL - 1} height={ROW - 2} fill={fill} fillOpacity={inserts[at] ? 0.45 : 1}
              stroke={keys.has(i) ? SITE_STROKE : undefined} strokeWidth="1.3" />
            <text x={x + CELL / 2} y={y + 17} textAnchor="middle" fontFamily="ui-monospace, monospace"
              fontSize="12" fill={inserts[at] ? "#526175" : undefined}>{residue}</text>
          </g>;
        })}
      </g>;
    })}
  </svg>;
}
