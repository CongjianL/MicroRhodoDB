"""Set up imports for release scripts that refer to one another by bare name."""
import sys
from pathlib import Path

FROZEN = Path(__file__).resolve().parent / "frozen"
if str(FROZEN) not in sys.path:
    sys.path.insert(0, str(FROZEN))
