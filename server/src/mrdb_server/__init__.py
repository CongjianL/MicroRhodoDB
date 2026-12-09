"""mrdb-server: identification jobs over HTTP (docs/adr/0002-online-identification-server.md).

The server never identifies anything itself. Each identification job runs `python -m microrhododb.identify` against
the identification bundle the server serves, so an online and a local identification are the same code path.
"""
__version__ = "1.7.2"   # equal to the microrhododb version it serves
