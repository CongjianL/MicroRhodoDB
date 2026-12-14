import { useLayoutEffect, useRef, useState, type CSSProperties } from "react";
import type { Verdict } from "../../data/identifyTypes";

export function helixLetter(index: number): string {
  const letter = String.fromCharCode(65 + index % 26);
  return index < 26 ? letter : helixLetter(Math.floor(index / 26) - 1) + letter;
}

function HelixBar({ letter, style }: { letter: string; style: CSSProperties }) {
  const bar = useRef<HTMLSpanElement>(null);
  const label = useRef<HTMLSpanElement>(null);
  const [fits, setFits] = useState(false);
  useLayoutEffect(() => {
    const track = bar.current!;
    const text = label.current!;
    const measure = () => setFits(track.getBoundingClientRect().width >= text.getBoundingClientRect().width);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(track);
    observer.observe(text);
    return () => observer.disconnect();
  }, []);
  return <span ref={bar} className="absolute inset-y-0 grid min-w-[2px] place-items-center rounded bg-teal-strong text-[10px] font-semibold text-white sm:text-xs" style={style}>
    <span ref={label} className={`w-max ${fits ? "" : "invisible"}`}>{letter}</span>
  </span>;
}

export function SequenceFeatures({ v }: { v: Verdict }) {
  const length = v.sequence_length;
  const hasPositions = v.domain_start !== undefined || v.domain_end !== undefined || v.tm_segments !== undefined
    || v.motif_positions !== undefined;
  const domain = v.domain_start != null && v.domain_end != null ? [v.domain_start, v.domain_end] as const : null;
  const segments = v.tm_segments ?? [];
  const motifs = (v.motif_positions ?? []).flatMap((pos, i) => pos == null ? [] : [{ pos, residue: v.helixC_motif?.[i] ?? "", site: [85, 89, 96][i] }]);
  const lysine = v.retinal_lysine === true ? v.retinal_lysine_position : null;

  if (!length || !hasPositions) return <section className="card space-y-2 p-4" aria-labelledby="sequence-features">
    <h3 id="sequence-features" className="text-lg">Sequence features</h3>
    <p className="text-sm text-ink-2">The map is unavailable because this verdict file does not report sequence feature coordinates.</p>
  </section>;

  const position = (residue: number) => `${100 * Math.min(Math.max(residue - 1, 0), length - 1) / Math.max(length - 1, 1)}%`;
  const range = (start: number, end: number) => ({ left: position(start), right: `calc(100% - ${position(end)})` });
  const ticks = [...new Set([1, ...[1, 2, 3].map((n) => Math.round(length * n / 4)), length])].filter((n) => n > 0);
  const domainLabel = domain ? `${v.domain_model ?? "Rhodopsin domain"} · ${domain[0]}–${domain[1]}` : null;

  return <figure className="card space-y-3 p-4" aria-labelledby="sequence-features">
    <figcaption className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
      <h3 id="sequence-features" className="text-lg">Sequence features</h3>
      <span className="text-sm text-ink-2">Positions in the query sequence</span>
    </figcaption>
    {!domain && !segments.length && !motifs.length && lysine == null ? <p className="text-sm text-ink-2">No sequence features were reported.</p> : null}
    <div aria-hidden="true">
      <div className="grid grid-cols-[5rem_minmax(0,1fr)] items-center gap-x-2 gap-y-3 text-xs sm:grid-cols-[7rem_minmax(0,1fr)] sm:text-sm">
        <span>Domain</span>
        <div className="relative h-6 rounded bg-subtle">
          {domain ? <span className="absolute inset-y-0 rounded border border-accent bg-accent-soft" style={range(...domain)} /> : null}
        </div>
        <span>TM helices</span>
        <div className="relative h-6 rounded bg-subtle">
          {segments.map(([start, end], i) => <HelixBar key={i} letter={helixLetter(i)} style={range(start, end)} />)}
        </div>
        <span>Key residues</span>
        <div className="relative h-6 rounded bg-subtle">
          {motifs.map(({ pos, site }) => <span key={site} className="absolute inset-y-0 w-0.5 bg-accent-strong" style={{ left: position(pos) }} />)}
          {lysine != null ? <span className="absolute inset-y-0 w-1 bg-warn" style={{ left: position(lysine) }} /> : null}
        </div>
        <span>Residue</span>
        <div className="relative h-5 border-t border-line-strong font-mono">
          {ticks.map((tick) => <span key={tick} className={`absolute top-0 border-t border-line-strong pt-0.5 whitespace-nowrap ${tick === length && length > 1 ? "-translate-x-full" : tick === 1 ? "" : "-translate-x-1/2"}`}
            style={{ left: position(tick) }}>{tick}</span>)}
        </div>
      </div>
      <div className="mt-2 flex flex-wrap gap-x-3 gap-y-1 text-xs text-ink-2">
        {domainLabel ? <span>{domainLabel}</span> : null}
        {motifs.length ? <span><span className="mr-1 inline-block size-2 bg-accent-strong" />Motif {motifs.map(({ residue, pos }) => `${residue}${pos}`).join(", ")}</span> : null}
        {lysine != null ? <span><span className="mr-1 inline-block size-2 bg-warn" />Retinal lysine K{lysine}</span> : null}
      </div>
    </div>
    <ul aria-label="Sequence feature coordinates" className="sr-only">
      <li>Sequence length {length} residues</li>
      {domain ? <li>{v.domain_model ?? "Rhodopsin domain"} from residue {domain[0]} to {domain[1]}</li> : null}
      {segments.map(([start, end], i) => <li key={i}>TM helix {helixLetter(i)} from residue {start} to {end}</li>)}
      {motifs.map(({ pos, residue, site }) => <li key={site}>Helix-C motif site {site}, {residue ? `residue ${residue}${pos}` : `query residue ${pos}`}</li>)}
      {lysine != null ? <li>Retinal Schiff-base lysine at residue {lysine}</li> : null}
    </ul>
  </figure>;
}
