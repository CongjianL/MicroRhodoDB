/**
 * Evidence page selections. records-index.json has one row per source entry; every row of a record carries the
 * record's calls, and is_mrdb_representative marks one row per record. The explorer and the conflict list count
 * records (the representative rows), so their numbers equal the record counts in summary.json (ADR 0005).
 */
import type { Publications } from "../data/types";
import type { IndexRow } from "./browse";
import { basisCategory } from "./stats";

export type PubRef = { pmid: string | null; doi: string | null; role: string; support: boolean };

export interface ExplorerFilter {
  level: string;
  basis: string;
  group: string;
  conflict: boolean;
  eng: boolean;
}

/** One row per record (its representative source entry) matching the explorer filters. */
export function explorerRows(rows: readonly IndexRow[], f: ExplorerFilter): IndexRow[] {
  return rows.filter((r) =>
    r.is_mrdb_representative && (f.eng || r.counts_eligible) && (!f.level || r.evidence_level === f.level) &&
    (!f.basis || basisCategory(r.function_basis) === f.basis) && (!f.group || r.membership_group === f.group) &&
    (!f.conflict || r.call_conflict));
}

/** Records with a function-call conflict, one row per record. */
export function conflictRows(rows: readonly IndexRow[]): IndexRow[] {
  return rows.filter((r) => r.is_mrdb_representative && r.call_conflict);
}

/** Publication links keyed by source entry. */
export function pubMap(p: Publications): Map<string, PubRef[]> {
  const m = new Map<string, PubRef[]>();
  for (const l of p.links) {
    const acc = (l as { source_acc?: string }).source_acc;
    if (!acc) continue;
    const arr = m.get(acc) ?? [];
    arr.push({ pmid: l.pmid, doi: l.doi, role: l.link_role, support: l.counts_as_support });
    m.set(acc, arr);
  }
  return m;
}

/** Publication links of every source entry of a record, keyed by MRDB accession (the representative's first). */
export function recordPubMap(rows: readonly IndexRow[], bySource: Map<string, PubRef[]>): Map<string, PubRef[]> {
  const m = new Map<string, PubRef[]>();
  const ordered = [...rows].sort((a, b) => Number(b.is_mrdb_representative) - Number(a.is_mrdb_representative));
  for (const r of ordered) {
    const refs = bySource.get(r.source_acc);
    if (refs?.length) m.set(r.mrdb_acc, [...(m.get(r.mrdb_acc) ?? []), ...refs]);
  }
  return m;
}
