"""Release tests for MicroRhodoDB-Env v0.1.0 (the environmental companion database).

Set MRDB_ENV_DB to the built database; tests skip when it is absent.
"""
import hashlib
import os
import sqlite3

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ENV_DB = os.environ.get("MRDB_ENV_DB", os.path.join(REPO, "releases_env", "v0.1.0", "db", "microrhododb_env_v0.1.0.sqlite"))
MRDB = os.path.join(REPO, "releases", "v1.6.2", "db", "microrhododb_v1.6.2.sqlite")
MRDB_SHA256 = "7f2bf0c766ffa1f3f2730c493a1bbeca8b50871f6e2a2f462ab6f9c49dc03288"
ENVPKG = os.path.join(REPO, "envpkg", "gtdb_r232")
STATUSES = {"in_microrhododb", "typeI_member_like", "typeI_candidate_like", "heliorhodopsin_like",
            "boundary_or_unresolved_like", "below_threshold", "not_rhodopsin"}

pytestmark = pytest.mark.skipif(not os.path.exists(ENV_DB), reason="MicroRhodoDB-Env database not built")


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


def test_integrity(con):
    assert q(con, "PRAGMA integrity_check") == "ok"


def test_envpkg_checksums():
    for line in open(os.path.join(ENVPKG, "SHA256SUMS")):
        want, name = line.split()
        assert sha256(os.path.join(ENVPKG, name)) == want, name


@pytest.mark.skipif(not os.path.exists(MRDB), reason="MicroRhodoDB v1.6.2 not present")
def test_microrhododb_untouched():
    assert sha256(MRDB) == MRDB_SHA256


def test_sequence_hashes(con):
    for acc, h, s in con.execute("SELECT env_acc, seq_sha256, sequence FROM env_sequence"):
        assert hashlib.sha256(s.upper().replace("*", "").encode()).hexdigest() == h, acc


def test_accessions(con):
    accs = [r[0] for r in con.execute("SELECT env_acc FROM env_sequence ORDER BY seq_sha256")]
    assert accs == [f"MRDBE{i:07d}" for i in range(1, len(accs) + 1)]


def test_proteins_link_to_sequences(con):
    assert q(con, "SELECT COUNT(*) FROM env_protein p LEFT JOIN env_sequence s USING(env_acc) WHERE s.env_acc IS NULL") == 0
    assert q(con, "SELECT COUNT(*) FROM env_protein p JOIN env_sequence s USING(env_acc) "
                  "WHERE p.seq_sha256 != s.seq_sha256") == 0
    bad = q(con, """SELECT COUNT(*) FROM env_sequence s JOIN (SELECT env_acc, COUNT(*) n FROM env_protein GROUP BY 1) p
                    USING(env_acc) WHERE CAST(s.n_proteins AS INTEGER) != p.n""")
    assert bad == 0
    assert q(con, "SELECT COUNT(*) FROM env_protein p LEFT JOIN env_genome g USING(genome) WHERE g.genome IS NULL") == 0


def test_statuses(con):
    got = {r[0] for r in con.execute("SELECT DISTINCT env_status FROM env_sequence")}
    assert got <= STATUSES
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
    bad = q(con, """SELECT COUNT(*) FROM env_genome g LEFT JOIN
                    (SELECT genome, SUM(call='typeI') t, SUM(call='helio') h, SUM(call='other') o FROM env_protein GROUP BY 1) p
                    USING(genome)
                    WHERE g.n_typeI != COALESCE(p.t, 0) OR g.n_helio != COALESCE(p.h, 0) OR g.n_other != COALESCE(p.o, 0)""")
    assert bad == 0


def test_prevalence_view(con):
    assert q(con, "SELECT SUM(n_genomes) FROM v_env_prevalence_phylum") == q(con, "SELECT COUNT(*) FROM env_genome")


def test_data_dictionary_complete(con):
    objs = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type IN ('table','view') "
                                      "AND name NOT LIKE 'sqlite_%'")}
    for o in objs:
        cols = {r[1] for r in con.execute(f'PRAGMA table_info("{o}")')}
        got = {r[0] for r in con.execute("SELECT column_name FROM data_dictionary WHERE object_name = ?", (o,))}
        assert cols == got, o
