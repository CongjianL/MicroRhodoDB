"""mrdb-server: serve identification jobs over HTTP (server/README.md).

Settings come from environment variables (MRDB_DATA, MRDB_RELEASE, MRDB_CACHE, MRDB_THREADS, MRDB_JOB_TIMEOUT, the
limits, MRDB_TRUSTED_PROXIES, MRDB_CORS_ORIGINS); see server/README.md. One process, one worker thread: jobs run one
at a time. Uvicorn's access log is off (the reverse proxy logs time, address, path and status), and Uvicorn's own
X-Forwarded-For handling is off (the app trusts it only from MRDB_TRUSTED_PROXIES).
"""
import argparse
import logging
import os
import sys

from . import __version__


def build_parser():
    ap = argparse.ArgumentParser(prog="mrdb-server", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--host", default=os.environ.get("MRDB_HOST", "127.0.0.1"),
                    help="address to listen on (default MRDB_HOST, else 127.0.0.1)")
    ap.add_argument("--port", type=int, default=int(os.environ.get("MRDB_PORT", "8000")),
                    help="port (default MRDB_PORT, else 8000)")
    ap.add_argument("--version", action="version", version=f"mrdb-server {__version__}")
    return ap


def uvicorn_config(app, host, port):
    import uvicorn
    return uvicorn.Config(app, host=host, port=port, workers=1, access_log=False, proxy_headers=False,
                          server_header=False, log_config=None, timeout_graceful_shutdown=10)


def main(argv=None):
    a = build_parser().parse_args(sys.argv[1:] if argv is None else argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    import uvicorn
    from .app import create_app
    uvicorn.Server(uvicorn_config(create_app(), a.host, a.port)).run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
