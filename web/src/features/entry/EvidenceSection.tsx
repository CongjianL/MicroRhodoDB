import { href } from "../../app/routes";
import { EvidenceBadge, FlagBadge, FunctionLabel } from "../../components/Badges";
import { loadEvidenceIndex, useResource } from "../../data/loaders";
import type { MrdbEntry, SourceRecord, Vocabulary } from "../../data/types";
import { EVIDENCE_LEVELS } from "../../lib/format";
import { Row, Section, fmtNum, na } from "./ui";
import { POLICY_SUMMARY } from "../../lib/policies";

export function EvidenceSection({ entry, src, vocab }: { entry: MrdbEntry; src: SourceRecord; vocab: Vocabulary }) {
  const fn = src.function;
  const evDef = new Map(vocab.evidence_level.map((e) => [e.level, e.definition]));
  const ev = useResource(loadEvidenceIndex, []);
  const idx = ev.state === "ready" ? ev.data : null;
  const overrideMembers = fn.override_rule && idx ? idx.override_rules[fn.override_rule]?.length : undefined;

  return (
    <Section id="evidence" title="Functional evidence" lead="The functional class and the evidence level are separate fields: the level says how the class is supported, not how likely it is.">
      <div className="grid gap-6 xl:grid-cols-2">
        <div className="card p-4">
          <h3 className="text-base" data-testid="ev-call-heading">Call for {entry.mrdb_acc} (this sequence)</h3>
          {entry.sources.length > 1 ? <p className="mt-1 text-xs text-ink-2">One call per record: every source entry of {entry.mrdb_acc} shows the same class, level and basis (ADR 0005).</p> : null}
          <dl className="mt-2">
            <Row k="Functional class"><FunctionLabel func={fn.func_class} /> <code className="text-xs text-ink-2">{fn.func_class}</code></Row>
            <Row k="Evidence level" testId="ev-level">
              <EvidenceBadge level={fn.evidence_level} definition={evDef.get(fn.evidence_level)} long />
              {fn.evidence_level === "E5" ? (
                <span className="mt-1 block text-sm" data-testid="ev-e5-note">E5 means the function is unassigned or uncertain. It is not evidence that the protein lacks a function.</span>
              ) : null}
            </Row>
            <Row k="Function basis" testId="ev-basis">
              {na(fn.function_basis)}
              {fn.evidence_level === "E1" && fn.e1_representative ? (
                <span className="mt-1 block text-sm" data-testid="ev-assayed">assayed: <a className="font-mono" href={href.record(fn.e1_representative)}>{fn.e1_representative}</a>
                  {fn.e1_representative !== src.source_acc ? <span className="text-ink-2"> · {src.source_acc} itself has no experimental measurement; the E1 call comes from the identical sequence {fn.e1_representative}.</span> : null}
                </span>
              ) : null}
            </Row>
            {fn.exp_class ? (
              <Row k="Experimental class (E1)">
                <code>{fn.exp_class}</code>
                <span className="mt-1 block text-xs text-ink-2">Class recorded from experimental characterization, as stored in v2.0.0.</span>
              </Row>
            ) : null}
            <Row k="Assayed source entry (E1 representative)">
              {fn.e1_representative ? <a className="font-mono" href={href.record(fn.e1_representative)}>{fn.e1_representative}</a> : na(null, "Not applicable")}
              <span className="mt-1 block text-xs text-ink-2">The source entry whose experiment supports the E1 call of {entry.mrdb_acc}; distinct from the MRDB representative ({entry.representative_source_acc}).</span>
            </Row>
            <Row k="E2 transfer reference">
              {fn.e2_ref ? <><a className="font-mono" href={href.record(fn.e2_ref)}>{fn.e2_ref}</a>{fn.e2_identity !== null ? ` · identity ${fmtNum(fn.e2_identity, 3)}` : ""}</> : na(null, "Not applicable")}
            </Row>
            <Row k="Clade function (E3/E4 reasoning)">
              {na(fn.clade_function)}
              {src.phylogeny.clade_function_source ? <span className="text-sm text-ink-2"> · from {src.phylogeny.clade_function_source}</span> : null}
            </Row>
            <Row k="Override rule">{fn.override_rule ? <><code>{fn.override_rule}</code>{overrideMembers !== undefined ? <span className="text-sm text-ink-2"> · applied to {overrideMembers} records</span> : null}</> : na(null, "None")}</Row>
            <Row k="v1.4 functional class">{na(fn.func_class_v14)}</Row>
          </dl>
        </div>

        <div className="space-y-4">
          <div className={`card p-4 ${fn.call_conflict ? "border-warn-line" : ""}`} data-testid="ev-conflict">
            <h3 className="text-base">Call conflict</h3>
            {fn.call_conflict ? (
              <p className="mt-1 text-sm"><FlagBadge tone="warn">conflict</FlagBadge> {na(fn.call_conflict_detail, "Detail not recorded")}</p>
            ) : (
              <p className="mt-1 text-sm">No call conflict recorded for {entry.mrdb_acc}.</p>
            )}
            {idx?.function_conflict_rule ? <p className="mt-2 text-xs text-ink-2">{POLICY_SUMMARY.conflict} Rule as stored (historical, v1.6.0 release metadata): “{idx.function_conflict_rule}”</p> : null}
          </div>
          {src.membership.curated_override ? (
            <div className="card p-4" data-testid="ev-curated">
              <h3 className="text-base">Curated membership override</h3>
              <p className="mt-1 text-sm">{src.membership.curated_override.rationale}</p>
            </div>
          ) : null}
          {src.engineering.is_engineered ? (
            <div className="card p-4" data-testid="ev-engineered">
              <h3 className="text-base">Engineered construct policy</h3>
              <p className="mt-1 text-sm">{POLICY_SUMMARY.engineered}</p>
              {idx?.engineered_policy ? <p className="mt-1 text-xs text-ink-2">Policy as stored (historical, v1.6.0 release metadata): “{idx.engineered_policy}”</p> : null}
            </div>
          ) : null}
          <div className="card p-4">
            <h3 className="text-base">Evidence levels</h3>
            <dl className="mt-1 text-sm">
              {EVIDENCE_LEVELS.map((l) => (
                <div key={l} className={`flex gap-2 py-1 ${l === fn.evidence_level ? "font-semibold" : ""}`}>
                  <dt><EvidenceBadge level={l} /></dt>
                  <dd>{evDef.get(l)}</dd>
                </div>
              ))}
            </dl>
            <p className="mt-2 text-xs text-ink-2">{vocab.evidence_note}</p>
          </div>
        </div>
      </div>
    </Section>
  );
}
