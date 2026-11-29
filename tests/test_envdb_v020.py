"""Release tests for MicroRhodoDB-Env v0.2.0 (GTDB R232 + MGnify catalogues).

Environment:
    MRDB_ENVDB    v0.2.0 database under test (default releases_env/v0.2.0/db/microrhododb_env_v0.2.0.sqlite)
    MRDB_ENVDB_PREV  v0.1.0 database whose accessions must be kept (default releases_env/v0.1.0/db/...)
Tests skip when a database is absent.
"""
import hashlib
import os
import sqlite3

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_DB = os.environ.get("MRDB_ENVDB", os.path.join(REPO, "releases_env/v0.2.0/db/microrhododb_env_v0.2.0.sqlite"))
PREV = os.environ.get("MRDB_ENVDB_PREV", os.path.join(REPO, "releases_env/v0.1.0/db/microrhododb_env_v0.1.0.sqlite"))
MRDB = os.path.join(REPO, "releases", "v1.6.2", "db", "microrhododb_v1.6.2.sqlite")
MRDB_SHA256 = "7f2bf0c766ffa1f3f2730c493a1bbeca8b50871f6e2a2f462ab6f9c49dc03288"
ENVPKGS = [os.path.join(REPO, "envpkg", d) for d in ("gtdb_r232", "mgnify")]
STATUSES = {"in_microrhododb", "typeI_member_like", "typeI_candidate_like", "heliorhodopsin_like",
            "boundary_or_unresolved_like", "below_threshold", "not_rhodopsin"}
MGNIFY_GENOMES = {"chicken-gut v1.0.1": 862, "cow-rumen v1.0.1": 1483, "honeybee-gut v1.0": 126,
                  "human-gut v3.0": 4597, "mouse-gut v1.0": 1882, "non-model-fish-gut v2.0": 101,
                  "pig-gut v1.0": 810, "sheep-rumen v1.0": 841, "soil v1.0": 8273, "zebrafish-fecal v1.0": 55}

pytestmark = pytest.mark.skipif(not os.path.exists(ENV_DB), reason="MicroRhodoDB-Env v0.2.0 not built")


def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


@pytest.fixture(scope="module")
def con():
    c = sqlite3.connect(f"file:{ENV_DB}?mode=ro", uri=True)
    yield c
    c.close()


def q(con, s):
    return con.execute(s).fetchone()[0]


def test_integrity_and_version(con):
    assert q(con, "PRAGMA integrity_check") == "ok"
    assert q(con, "SELECT value FROM release_metadata WHERE key='version'") == "0.2.0"


def test_envpkg_checksums():
    for d in ENVPKGS:
        for line in open(os.path.join(d, "SHA256SUMS")):
            want, name = line.split()
            assert sha256(os.path.join(d, name)) == want, (d, name)


@pytest.mark.skipif(not os.path.exists(MRDB), reason="MicroRhodoDB v1.6.2 not present")
def test_microrhododb_untouched():
    assert sha256(MRDB) == MRDB_SHA256


def test_sequence_hashes(con):
    for acc, h, s in con.execute("SELECT env_acc, seq_sha256, sequence FROM env_sequence"):
        assert hashlib.sha256(s.upper().replace("*", "").encode()).hexdigest() == h, acc


@pytest.mark.skipif(not os.path.exists(PREV), reason="MicroRhodoDB-Env v0.1.0 not present")
def test_accessions_continue_previous_release(con):
    p = sqlite3.connect(f"file:{PREV}?mode=ro", uri=True)
    old = dict(p.execute("SELECT seq_sha256, env_acc FROM env_sequence"))
    p.close()
    now = dict(con.execute("SELECT seq_sha256, env_acc FROM env_sequence"))
    assert {h: now.get(h) for h in old} == old                      # every v0.1.0 accession kept, same sequence
    new = sorted(h for h in now if h not in old)                    # appended in SHA-256 order
    n0 = max(int(v[5:]) for v in old.values())
    assert [now[h] for h in new] == [f"MRDBE{n0 + i:07d}" for i in range(1, len(new) + 1)]
    assert len(set(now.values())) == len(now)


def test_genomes_per_collection(con):
    got = dict(con.execute("SELECT source_collection, COUNT(*) FROM env_genome GROUP BY 1"))
    assert got.pop("GTDB R232") == 199923
    assert got == {f"MGnify {k}": v for k, v in MGNIFY_GENOMES.items()}
    # MGnify genomes were staged at completeness >= 90, contamination <= 5
    assert q(con, "SELECT COUNT(*) FROM env_genome WHERE source_collection LIKE 'MGnify %' AND is_high_quality != 1") == 0


def test_proteins_link_to_sequences_and_genomes(con):
    assert q(con, "SELECT COUNT(*) FROM env_protein p LEFT JOIN env_sequence s USING(env_acc) WHERE s.env_acc IS NULL") == 0
    assert q(con, "SELECT COUNT(*) FROM env_protein p JOIN env_sequence s USING(env_acc) "
                  "WHERE p.seq_sha256 != s.seq_sha256") == 0
    assert q(con, """SELECT COUNT(*) FROM env_sequence s JOIN (SELECT env_acc, COUNT(*) n FROM env_protein GROUP BY 1) p
                     USING(env_acc) WHERE s.n_proteins != p.n""") == 0
    assert q(con, "SELECT COUNT(*) FROM env_protein p LEFT JOIN env_genome g USING(genome) "
                  "WHERE g.genome IS NULL OR g.source_collection != p.source_collection") == 0
    assert q(con, "SELECT COUNT(*) FROM env_sequence WHERE env_acc NOT IN (SELECT env_acc FROM env_protein)") == 0


def test_collections_column(con):
    # GROUP_CONCAT separates with ','; collection names have no comma
    want = {a: ";".join(sorted(set(c.split(",")))) for a, c in con.execute(
        "SELECT env_acc, GROUP_CONCAT(source_collection) FROM env_protein GROUP BY 1")}
    got = dict(con.execute("SELECT env_acc, collections FROM env_sequence"))
    assert got == want


def test_mgnify_only_sequences(con):
    # sequences found only in MGnify and not in MicroRhodoDB: the 40 placed in the v0.2.0 scan
    n = q(con, "SELECT COUNT(*) FROM env_sequence WHERE collections NOT LIKE '%GTDB R232%' AND release_mrdb_acc IS NULL")
    assert n == 40
    assert q(con, """SELECT COUNT(*) FROM env_sequence WHERE collections NOT LIKE '%GTDB R232%'
                     AND release_mrdb_acc IS NULL AND rt003_clade_call_qc_primary IS NULL AND ht001_clade_call_qc IS NULL""") == 0


def test_statuses(con):
    assert {r[0] for r in con.execute("SELECT DISTINCT env_status FROM env_sequence")} <= STATUSES
    assert q(con, "SELECT COUNT(*) FROM env_sequence WHERE (release_mrdb_acc IS NOT NULL) != (env_status = 'in_microrhododb')") == 0


@pytest.mark.skipif(not os.path.exists(MRDB), reason="MicroRhodoDB v1.6.2 not present")
def test_links_to_microrhododb_are_identical_sequences(con):
    m = sqlite3.connect(f"file:{MRDB}?mode=ro", uri=True)
    seqs = {}
    for acc, s in m.execute("SELECT a.mrdb_acc, p.sequence FROM accession_map a JOIN protein p USING(source_acc)"):
        seqs.setdefault(acc, set()).add(hashlib.sha256(s.upper().replace("*", "").encode()).hexdigest())
    for acc, h in con.execute("SELECT release_mrdb_acc, seq_sha256 FROM env_sequence WHERE release_mrdb_acc IS NOT NULL"):
        assert h in seqs.get(acc, set()), acc


def test_genome_counts_match_proteins(con):
    assert q(con, """SELECT COUNT(*) FROM env_genome g LEFT JOIN
                     (SELECT genome, SUM(call='typeI') t, SUM(call='helio') h, SUM(call='other') o FROM env_protein GROUP BY 1) p
                     USING(genome)
                     WHERE g.n_typeI != COALESCE(p.t, 0) OR g.n_helio != COALESCE(p.h, 0) OR g.n_other != COALESCE(p.o, 0)""") == 0


def test_prevalence_view(con):
    assert q(con, "SELECT SUM(n_genomes) FROM v_env_prevalence_phylum") == q(con, "SELECT COUNT(*) FROM env_genome")
    assert {r[0] for r in con.execute("SELECT DISTINCT source_collection FROM v_env_prevalence_phylum")} == \
           {"GTDB R232"} | {f"MGnify {k}" for k in MGNIFY_GENOMES}


def test_scan_parameters_cover_collections(con):
    src = {r[0] for r in con.execute("SELECT DISTINCT source_collection FROM scan_parameter WHERE key = 'source'")}
    assert src == {"GTDB R232"} | {f"MGnify {k}" for k in MGNIFY_GENOMES}


def test_data_dictionary_complete(con):
    objs = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') "
                                      "AND name NOT LIKE 'sqlite_%'")}
    for o in objs:
        cols = {r[1] for r in con.execute(f'PRAGMA table_info("{o}")')}
        got = {r[0] for r in con.execute("SELECT column_name FROM data_dictionary WHERE object_name = ?", (o,))}
        assert cols == got, o
