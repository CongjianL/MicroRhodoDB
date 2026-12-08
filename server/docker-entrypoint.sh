#!/bin/sh
# The image's one entrypoint (server/Dockerfile), run after micromamba activates the environment:
#   docker run <image> my.faa -o v.tsv --json v.json   ->  mrdb-identify my.faa -o v.tsv --json v.json
#   docker run <image> fetch --list                    ->  mrdb-identify fetch --list
#   docker run <image> mrdb-server                     ->  the identification server
# Any other command on PATH (python, sh, mrdb-identify) runs as given; a first argument that is a file or an option
# always goes to mrdb-identify.
set -e
if [ "$#" -gt 0 ] && [ ! -e "$1" ] && [ "${1#-}" = "$1" ] && [ "$1" != fetch ] \
   && command -v "$1" >/dev/null 2>&1; then
  exec "$@"
fi
exec mrdb-identify "$@"
