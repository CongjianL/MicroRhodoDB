"""Release detection features with a fixed HMMER search space (ADR 0001)."""
import os

import pandas as pd

from . import _frozen  # make the frozen modules' bare imports available
import features_v140 as fx
import score_v150 as frozen_score
import scorer_v140 as sv
from family_flag import Z_FIXED as SEARCH_SPACE


def scan_domains(seqs, hmms, *, search_space=SEARCH_SPACE):
    """Collect the frozen feature inputs, keeping target and conditional domain E-values fixed."""
    alphabet = fx.Alphabet.amino()
    pipeline = fx.Pipeline(alphabet, Z=search_space, domZ=search_space)
    block = fx.DigitalSequenceBlock(
        alphabet, [fx.TextSequence(name=acc.encode(), sequence=seq).digitize(alphabet)
                   for acc, seq in seqs.items()])
    return {
        name: {
            fx._b2s(hit.name): {
                "score": float(hit.score),
                "evalue": float(hit.evalue),
                "doms": [{"score": float(domain.score),
                          "ali_hmm": (domain.alignment.hmm_from, domain.alignment.hmm_to),
                          "env": (domain.env_from, domain.env_to)} for domain in hit.domains],
                "best_dom_score": float(hit.best_domain.score),
            }
            for hit in pipeline.search_hmm(hmm, block)
        }
        for name, hmm in hmms.items()
    }


def compute(query_faa, seeds_faa, seed_meta_tsv, hmm01036, hmm18761, workdir, *,
            search_space=SEARCH_SPACE, hits=None):
    """Apply the frozen feature and score conventions to the domain hits."""
    os.makedirs(workdir, exist_ok=True)
    seqs = frozen_score.read_fasta(query_faa)
    seeds = frozen_score.read_fasta(seeds_faa)
    meta = pd.read_csv(seed_meta_tsv, sep="\t").set_index("acc")
    models = {"PF01036": hmm01036, "PF18761": hmm18761}
    if hits is None:
        hits = scan_domains(seqs, fx.load_hmms(models.values()), search_space=search_space)
    feat = pd.DataFrame([fx.domain_features(acc, seq, hits) for acc, seq in seqs.items()]).set_index("source_acc")
    lysines = {}
    for model, path in models.items():
        queries = {acc: seq for acc, seq in seqs.items()
                   if feat.at[acc, "primary_model"] == model and pd.notna(feat.at[acc, "dom_score"])}
        if not queries:
            continue
        seed_ids = [acc for acc in seeds if (meta.at[acc, "subfamily"] == "heliorhodopsin") == (model == "PF18761")]
        seed_rows = {f"{acc}|seed": seeds[acc] for acc in seed_ids}
        # Keep user IDs out of the seed namespace. The unpinned comparison mirrors the frozen scorer.
        query_ids = ({acc: acc for acc in queries} if search_space is None else
                     {f"mrdb_query_{i}": acc for i, acc in enumerate(queries)})
        aligned = {**seed_rows, **{name: queries[acc] for name, acc in query_ids.items()}}
        sto, ref = fx.run_hmmalign(frozen_score.HMMER_BIN, path, aligned, workdir, f"aln_{model}")
        reference = sto if search_space is None else {name: sto[name] for name in seed_rows}
        col = fx.lysine_column(reference, ref, set(seed_ids))
        for name, acc in query_ids.items():
            if name in sto and not name.endswith("|seed"):
                (lysines[acc],) = fx.read_lysine({name: sto[name]}, col).values()
    feat["has_retinal_lysine"] = [int(lysines.get(acc, (None, None))[0] == "K") for acc in feat.index]
    feat["retinal_pos"] = [lysines.get(acc, (None, None))[1] for acc in feat.index]
    work_seeds = os.path.join(workdir, "seeds.faa")
    with open(work_seeds, "w") as out:
        for acc, seq in seeds.items():
            out.write(f">{acc}\n{seq}\n")
    hom = fx.seed_homology(frozen_score.DIAMOND, query_faa, work_seeds, workdir, meta)
    if "source_acc" not in hom.columns:
        hom = pd.DataFrame({"source_acc": pd.Series(dtype=object), "seed_best_id": pd.Series(dtype=float),
                            "seed_best_cov": pd.Series(dtype=float), "seed_best_bits": pd.Series(dtype=float),
                            "seed_best_subfamily": pd.Series(dtype=object)})
    feat = feat.join(hom.set_index("source_acc"))
    for col in ("seed_best_id", "seed_best_cov"):
        feat[col] = feat[col].fillna(0.0)
    feat["kd_max"] = [sv.kd_descriptors(seqs[acc])["kd_max"] for acc in feat.index]
    ev = sv.evidence_vector(feat)
    out = feat.join(ev)
    out["score_unrounded"], out["membership_score"] = sv.score_from_evidence(ev)
    out["gate_has_domain"] = out.dom_score.notna()
    out["is_helio_primary"] = out.primary_model == "PF18761"
    out["gate_complete_core"] = out.hmm_cov.fillna(0) >= sv.THR["complete_core_min_cov"]
    out["gate_positive_typeI_margin"] = out.score_PF01036.fillna(0) > out.score_PF18761.fillna(0)
    out["membership_category"] = [
        sv.categorize(r.score_unrounded, r.gate_has_domain, r.is_helio_primary, bool(r.has_retinal_lysine),
                      r.gate_complete_core, r.gate_positive_typeI_margin, False)
        for r in out.itertuples()
    ]
    return out.reset_index()
