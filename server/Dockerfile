# MicroRhodoDB identification image (docs/adr/0002-online-identification-server.md): one image for local
# identification (default command mrdb-identify) and for the identification server (command mrdb-server).
#
# Build from the repository root (the build context is the repository; .dockerignore keeps it small):
#   docker build --platform linux/amd64 -f server/Dockerfile -t mrdb-identify .
# Build arguments:
#   MRDB_BUNDLES    release tags whose identification bundles are installed (default "v2.2.0"; "" for none, as in CI).
#                   Each comes from server/bundles/mrdb-identify-bundle_<tag>.tar.gz if present (bind-mounted, so
#                   the archive is in no image layer), else it is downloaded; either way `mrdb-identify fetch`
#                   checks the pinned SHA-256. Needs BuildKit (the default builder of current Docker).
#   MRDB_TEST_DEPS  1 also installs pytest and httpx (server[test]) for the CI tests; default 0.
FROM --platform=linux/amd64 mambaorg/micromamba:2.10.0-debian13-slim@sha256:e1476182cd40eb1f7c0cfae4adec9bfd78f3d7f05c61368306abfdc8939c1198

# The pinned identification environment (HMMER, DIAMOND, MAFFT, EPA-ng, pyhmmer, ete3, ...), installed unchanged.
COPY --chown=$MAMBA_USER:$MAMBA_USER workflow/envs/identify.yml /tmp/identify.yml
RUN micromamba install --yes --name base --file /tmp/identify.yml \
 && micromamba clean --all --yes \
 && rm /tmp/identify.yml
ARG MAMBA_DOCKERFILE_ACTIVATE=1

# Install the identification package, query API and server in that order.
ARG MRDB_TEST_DEPS=0
COPY --chown=$MAMBA_USER:$MAMBA_USER pyproject.toml README.md LICENSE /tmp/mrdb/
COPY --chown=$MAMBA_USER:$MAMBA_USER identify/ /tmp/mrdb/identify/
COPY --chown=$MAMBA_USER:$MAMBA_USER src/ /tmp/mrdb/src/
# server/ file by file: the bundle archives in server/bundles/ never enter a layer (they are bind-mounted below)
COPY --chown=$MAMBA_USER:$MAMBA_USER server/pyproject.toml server/README.md server/constraints.txt \
     server/docker-entrypoint.sh /tmp/mrdb/server/
COPY --chown=$MAMBA_USER:$MAMBA_USER server/src/ /tmp/mrdb/server/src/
RUN cd /tmp/mrdb \
 && python -m pip install --no-cache-dir --no-deps ./identify \
 && python -m pip install --no-cache-dir --no-deps . \
 && extra="" && if [ "$MRDB_TEST_DEPS" = 1 ]; then extra="[test]"; fi \
 && python -m pip install --no-cache-dir -c server/constraints.txt "./server$extra" \
 && install -m 0755 server/docker-entrypoint.sh /opt/conda/bin/mrdb-entrypoint \
 && mrdb-identify --help >/dev/null && mrdb-server --help >/dev/null

# Keep the bundled CNN weights and the separately downloaded ProtT5 weights out of the image.
# The model volume supplies both; see server/README.md.
RUN python -m pip install --no-cache-dir --index-url https://download.pytorch.org/whl/cpu "torch==2.15.0+cpu" \
 && python -m pip install --no-cache-dir "transformers==4.57.6" \
      "tmbed @ https://github.com/BernhoferM/TMbed/archive/8cee893523eb655bc9485c00c65336d27a236191.tar.gz" \
 && cnn="$(python -c 'import sysconfig; print(sysconfig.get_path("purelib") + "/tmbed/models/cnn")')" \
 && rm -r "$cnn" && ln -s /opt/mrdb/tmbed-model/cnn "$cnn"

# Identification bundles, installed read-only into the image's cache.
ARG MRDB_BUNDLES="v2.2.0"
ENV MRDB_CACHE=/opt/mrdb/cache
USER root
RUN mkdir -p /opt/mrdb/cache && chown $MAMBA_USER:$MAMBA_USER /opt/mrdb/cache
USER $MAMBA_USER
RUN --mount=type=bind,source=server/bundles,target=/tmp/bundles \
    for tag in $MRDB_BUNDLES; do \
      archive="/tmp/bundles/mrdb-identify-bundle_${tag}.tar.gz"; \
      if [ -f "$archive" ]; then mrdb-identify fetch "$tag" --from "$archive"; else mrdb-identify fetch "$tag"; fi \
      || exit 1; \
      MRDB_REFSET_CACHE="$MRDB_CACHE/reference_sets" mrdb-identify reference-sets --release "$tag" --build || exit 1; \
    done \
 && chmod -R a+rX,a-w /opt/mrdb/cache \
 && mrdb-identify fetch --list \
 && rm -rf /tmp/mrdb

# Runs as a user that owns neither the environment nor the bundles; only /data (job data) is its own.
USER root
RUN useradd --system --uid 10001 --create-home --shell /usr/sbin/nologin mrdb \
 && mkdir -p /data /work && chown mrdb:mrdb /data /work
USER mrdb
ENV PATH=/opt/conda/bin:$PATH \
    MRDB_DATA=/data \
    MRDB_TM=tmbed \
    MRDB_TMBED_MODEL=/opt/mrdb/tmbed-model \
    MRDB_HOST=0.0.0.0 \
    MRDB_PORT=8000 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1
WORKDIR /work
EXPOSE 8000
ENTRYPOINT ["/usr/local/bin/_entrypoint.sh", "/opt/conda/bin/mrdb-entrypoint"]
CMD ["--help"]
