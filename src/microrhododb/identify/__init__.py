"""Compatibility import for the separately installed identification package."""
try:
    from mrdb_identify import *
    from mrdb_identify import __all__
except ModuleNotFoundError as exc:
    if exc.name != "mrdb_identify":
        raise
    raise ImportError('Identification requires pip install "microrhododb[identify]"') from exc
