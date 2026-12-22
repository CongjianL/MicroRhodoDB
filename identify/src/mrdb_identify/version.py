from importlib.metadata import PackageNotFoundError, version

try:
    __version__ = version("mrdb-identify")
except PackageNotFoundError:
    __version__ = "2.2.0"
