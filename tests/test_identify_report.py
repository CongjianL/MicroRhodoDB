"""The identification report: values shown next to a verdict."""
import sys
from pathlib import Path
from types import SimpleNamespace as N

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "identify" / "src"))
from mrdb_identify.run import reported_clade_lwr  # noqa: E402


def test_reported_clade_lwr_is_the_weight_behind_the_reported_clade():
    p = N(clade_id="MR_CLD3_009", clade_lwr=0.95, subclade_id="MR_CLD3_B01", subclade_lwr=1.0000001)
    assert reported_clade_lwr(N(clade_id="MR_CLD3_009"), p) == 0.95
    backbone = N(clade_id="no_clade", clade_lwr=0.0, subclade_id="MR_CLD3_B01", subclade_lwr=0.93)
    assert reported_clade_lwr(N(clade_id="MR_CLD3_B01"), backbone) == 0.93   # level-2 group promoted to clade
    assert reported_clade_lwr(N(clade_id="MR_CLD3_B01"), p) == 1.0
    assert reported_clade_lwr(N(clade_id=None), p) is None                  # unassigned, e.g. heliorhodopsin outgroup
    assert reported_clade_lwr(N(clade_id="MR_CLD3_009"), None) is None       # identical reference tip, not placed
