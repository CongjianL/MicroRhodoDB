# MicroRhodoDB identification server

Online identification of protein queries against a frozen MicroRhodoDB release
(`docs/adr/0002-online-identification-server.md`). You submit sequences as an identification job, the server
identifies them with `mrdb-identify` against the release's identification bundle, and you fetch the verdict file.
[Open Identify](https://microrhododb.org/#/identify)

The server does no identification of its own. Each job runs the same `mrdb-identify` command, with the same
bundle, that a local user runs. An online and a local identification of the same queries against the same release
give the same detection, classification and function hint. The report names the optional TM-helix predictor,
which can differ between online and local runs.

One container image holds both: `mrdb-identify` for local use (its default command) and `mrdb-server`.

## Privacy

- The server runs in the United States. Submitted sequences are processed there.
- **Do not submit confidential or unpublished sequences.** Identify them on your own computer with the local
  option (the container image or `mrdb-identify`); nothing leaves your machine.
- Sequence-job queries and all verdicts are deleted 7 days after submission. The uploaded proteome is deleted
  when its scan finishes or fails. Nothing is added to a release (`docs/adr/0001`).
- The server never logs request bodies, sequences or query IDs. The reverse proxy logs the time, client address,
  method, path and status of each request (no query strings, bodies or headers). In logged paths a job ID is cut to
  its first 6 characters plus `...`, as in the server's own log, so the logs never hold a whole job ID. The logs
  are rotated daily and deleted after 14 days.
- A job is reachable only through its ID, a random 192-bit value. Anyone who has the ID can read the verdicts until
  they expire, so share it only with people who may see them. There is no list of jobs.
- The primary website calls the API from the same origin. The API allows cross-origin calls from the GitHub
  Pages mirror's origin (`https://congjianl.github.io`).

## API

All endpoints are under `/api/`. Times are ISO 8601 in UTC. Errors are JSON:
`{"error": "<code>", "detail": "<message>"}`.

### `GET /api/health`

```console
$ curl https://microrhododb.org/api/health
{"status": "ok", "accepting_jobs": true, "dataset_release": "2.2.0", "release_tag": "v2.2.0",
 "bundle_manifest_sha256": "…", "package_version": "2.2.0", "server_version": "2.2.0",
  "tm_predictor": "TMbed 1.0.2", "tm_max_queries": 50, "tm_max_length": 1500,
  "tools": {"hmmer": "3.4", "mafft": "7.526", "epa_ng": "0.3.8", "diamond": "2.1.10", "tm_predictor": "TMbed 1.0.2"},
  "thresholds": {"detection": 0.70, "member": 0.86},
  "models": ["PF01036.25", "PF18761.8", "MerMAID", "bestrhodopsin", "schizorhodopsin", "viral_rhodopsin", "xenorhodopsin"],
  "reference_sets": {"E1": 117, "E2": 256, "E3": 1574, "E4": 2285, "E5": 5172},
  "nearest_defaults": {"reference_set": "E5", "max_nearest": 10, "evalue": 0.00001, "min_identity": null},
  "nearest_ranges": {"reference_set": ["E1","E2","E3","E4","E5"], "max_nearest": {"min":1,"max":50},
                     "evalue": {"exclusive_min":0,"max":10}, "min_identity": {"min":0,"max":100}},
  "queue_length": 0, "running": 0, "queue_limit": 20,
  "fasta_limits": {"max_sequences": 500, "min_length": 30, "max_length": 5000, "max_bytes": 1000000},
  "proteome_limits": {"max_proteins": 100000, "max_bytes": 50000000, "max_upload_bytes": 50500000,
                      "min_length": 30, "max_length": 5000, "max_domain": 2000, "rate_limit": 3,
                      "failed_per_hour": 10, "upload_timeout_seconds": 120, "concurrent_uploads": 2, "queue_limit": 20,
                      "queue_length": 0, "running": 0, "accepting_jobs": true}}
```

`503` with `"status": "unavailable"` when the server has no identification bundle. The website enables the form
when `accepting_jobs` is true and uses `fasta_limits` to pre-check the input.
`tm_predictor` is null when prediction is disabled or its software or weights are unavailable. Jobs
still return verdicts and report eligible queries as `not_run` with a reason.
`tools` gives the installed versions used by the identification package. `models` lists the HMMs in the served
bundle. `thresholds` gives the detection and membership-score cutoffs.
`proteome_limits` gives equivalent information for the proteome queue, including the upload and decompressed limits.

### `POST /api/jobs`

Send the FASTA as the request body (`Content-Type: text/plain` or `text/x-fasta`), or as JSON `{"fasta": "..."}`
(`application/json`). JSON, URL-encoded and multipart forms accept a `fasta` string and optional search parameters.
Choose `reference_set` E1 through E5 (E3 includes E1–E3), `max_nearest` 1–50, `evalue` greater than zero and at
most 10, and an optional `min_identity` of 0–100 percent. Invalid values return `400 invalid_nearest_search`.
The defaults and sizes for the installed release are available from health. Jobs retain their settings across restarts.
JSON also accepts boolean `tm` and `nearest` options. Forms accept `true` or `on` to enable an option and `false`
or an empty value to disable it. An omitted option defaults to `true`, including for plain-text submissions and
jobs stored by older versions. Other values return `400 bad_request`. Setting `tm` to `false` skips TM-helix
prediction. Setting `nearest` to `false` skips the reference-set search and omits `nearest_tsv` from `urls`.

```console
$ curl --data-binary @my.faa -H 'Content-Type: text/plain' https://microrhododb.org/api/jobs
{"id": "Xb3…", "status": "queued", "submitted": "2026-12-07T10:00:00Z", "expires": "2026-12-14T10:00:00Z",
 "queries": 5, "release": "v2.2.0", "position": 1,
 "urls": {"status": "/api/jobs/Xb3…", "verdicts_json": "/api/jobs/Xb3…/verdicts.json",
          "verdicts_tsv": "/api/jobs/Xb3…/verdicts.tsv", "nearest_tsv": "/api/jobs/Xb3…/nearest.tsv"}}
```

`202 Accepted`, with `Location` set to the status URL. The FASTA is checked before the job is queued.

### `POST /api/proteome-jobs`

Send one protein FASTA in the request body with `Content-Type: text/x-fasta`, `text/plain`,
`application/octet-stream`, or `application/gzip` for a gzip file. The server streams the upload to disk and
validates the FASTA, decompressed size and protein count before queueing it in the proteome queue.
Uploads that fail while streaming or during FASTA validation count toward a separate hourly limit. The
application applies a read deadline to the entire upload body.

```console
$ curl --data-binary @organism.faa.gz -H 'Content-Type: application/gzip' https://microrhododb.org/api/proteome-jobs
```

The response is `202 Accepted` with the usual `Location` and job URLs under `/api/jobs/{id}`.
`kind` is `proteome` and `queries` counts all proteins in the upload. Request `?file_only=true` for
downloadable results only. The response and status include `file_only`, which the website uses to skip
the result views. `GET /api/jobs/{id}/summary.json` lists novel family pointers with
`total_proteins`, `with_domain`, `without_domain`, `too_short`, `too_long` and `nucleotide_like`.
The verdict files contain the proteins with a rhodopsin domain and use the same schema as sequence jobs.
During the scan, the status stage includes `proteins_scanned` and `proteins_total`.
If detection finds more domain-bearing proteins than the online limit, the job fails before downstream
identification and reports the count, the limit and a command to run locally.
The `queries.faa` endpoint is unavailable for proteome jobs.

### `GET /api/jobs/{id}`

```console
$ curl https://microrhododb.org/api/jobs/Xb3…
{"id": "Xb3…", "status": "done", "submitted": "…", "started": "…", "finished": "…", "expires": "…",
 "queries": 5, "release": "v2.2.0", "position": null, "error": null, "options": {"tm": true, "nearest": true}, "urls": {…}}
```

`status` is `queued`, `running`, `done` or `failed`. `position` is the place within the job's queue (1 is
at the front). `error` says why a job failed. Poll every few seconds.
While the job is running, `stage` is the current progress object or `null` until it can be read. An example is
`{"step":2,"of":5,"stage":"placement","label":"Placing on the reference tree"}`. The stages run in order as
`scoring`, `placement`, `nearest`, `tm`, and `writing`. The total excludes the nearest-record search when disabled
and TM-helix prediction when disabled, unavailable, or no queries are eligible.

### `GET /api/jobs/{id}/queries.faa`

Returns the stored query FASTA as `text/plain` with `Cache-Control: no-store`. It is available from submission
until the job is deleted or expires. A missing query file or unknown job returns `404 not_found`.

### `DELETE /api/jobs/{id}`

Deletes the stored queries, verdicts, and job status. It removes a queued job from the queue and stops a running
job and its tools before deleting the directory. The response is `204 No Content`, or `404 not_found` for an
unknown or expired job. Configured CORS origins can use this endpoint.

### `GET /api/jobs/{id}/verdicts.json` and TSV downloads

The verdict file (schema `identify-verdict` 1.3.0) and the TSV, exactly as `mrdb-identify --json` and `-o` write
them. The job page displays the verdicts. Users can also
[run `mrdb-identify` locally](https://github.com/CongjianL/MicroRhodoDB#identify-your-own-sequences) to produce TSV
for reading and JSON for programs.

```console
$ curl -o verdicts.json https://microrhododb.org/api/jobs/Xb3…/verdicts.json
$ curl -o verdicts.tsv  https://microrhododb.org/api/jobs/Xb3…/verdicts.tsv
$ curl -o nearest.tsv   https://microrhododb.org/api/jobs/Xb3…/nearest.tsv
```

`409` while the job is not done. `404` for an unknown or expired job, or for `nearest.tsv` when the search was
disabled. In that case the verdict file has `nearest_search: null` and `nearest_records: null` for each query.

The verdict file records tool versions, TM-helix prediction settings, thresholds, and 1-based query coordinates
for the domain envelope, helix-C motif and predicted TM segments where applicable.
Use `--tm none` and `--no-nearest` to skip the same stages locally. `--progress FILE` writes the same progress
object atomically at each stage transition.

### `GET /api/jobs/{id}/alignment.faa`

Returns the protein alignments for queries with a rhodopsin domain as `text/plain` with `Cache-Control: no-store`.
The completed job's `urls.alignment_faa` is present when the file exists. The endpoint returns `404` when the file
is absent, including unfinished jobs, older jobs, jobs run with nearest records disabled and deleted or expired jobs.
If the alignment step fails, the job still publishes verdicts and records the reason in `alignment_note`.

### Limits and error codes

| Limit | Default | Environment variable | Error |
|---|---|---|---|
| FASTA size | 1 MB (1,000,000 bytes) | `MRDB_MAX_FASTA_BYTES` | `413 too_large` |
| Sequences per job | 500 | `MRDB_MAX_SEQUENCES` | `400 too_many_sequences` |
| Sequence length | 30 to 5,000 residues | `MRDB_MIN_LENGTH`, `MRDB_MAX_LENGTH` | `400 sequence_too_short`, `sequence_too_long` |
| Submissions per client address | 10 per hour | `MRDB_RATE_LIMIT` | `429 rate_limited`, with `Retry-After` |
| Jobs waiting | 20 | `MRDB_QUEUE_LIMIT` | `503 busy`, with `Retry-After` |
| Proteome size after decompression | 50 MB (50,000,000 bytes) | `MRDB_PROTEOME_MAX_BYTES` | `413 too_large` |
| Proteins per proteome job | 100,000 | `MRDB_PROTEOME_MAX_PROTEINS` | `400 too_many_sequences` |
| Domain-bearing proteins per proteome job | 2,000 | `MRDB_PROTEOME_MAX_DOMAIN` | job `failed` after detection |
| Proteome submissions per client address | 3 per hour | `MRDB_PROTEOME_RATE_LIMIT` | `429 rate_limited`, with `Retry-After` |
| Failed proteome uploads per client address | 10 per hour | `MRDB_PROTEOME_FAILED_PER_HOUR` | `429 rate_limited`, with `Retry-After` |
| Time to read a proteome upload body | 120 seconds | `MRDB_PROTEOME_UPLOAD_TIMEOUT` (seconds) | `408 upload_timeout` |
| Proteome uploads and validations in progress across all addresses | 2 | `MRDB_PROTEOME_UPLOADS` | `503 busy`, with `Retry-After` |
| Proteome jobs waiting | 20 | `MRDB_PROTEOME_QUEUE_LIMIT` | `503 busy`, with `Retry-After` |
| Run time per job | 30 minutes | `MRDB_JOB_TIMEOUT` (seconds) | job `failed` |
| TM-helix predictions per job | first 50 queries with a rhodopsin domain, up to 1,500 residues of domain and flanks each | `MRDB_TM_MAX`, `MRDB_TM_MAX_LENGTH` | others `not_run` |
| Retention | 7 days after submission | `MRDB_RETENTION_DAYS` | `404 not_found` afterwards |

Other errors: `400 invalid_fasta` (no header first, or not UTF-8), `no_sequences`, `empty_id`, `duplicate_id`
(the same ID twice; IDs are the first word of the header), `empty_sequence`, `invalid_residues` (only the letters
A-Z and `*` are accepted), `nucleotide_sequence` (submit protein sequences), `bad_request` (JSON without a `fasta`
string); `415 unsupported_media_type`; `503 unavailable` (no identification bundle). Messages name the sequence
ID, never its sequence. Accepted jobs count towards the submission rate limits. For larger batches, use the local option.
Proteome scans count proteins outside the configured length range and skip them. The upload limit also allows
gzip overhead of 1% of the decompressed limit or 65,536 bytes, whichever is greater. An invalid or incomplete
gzip file returns `400 invalid_gzip`. Setting `MRDB_PROTEOME_RATE_LIMIT=0` disables new proteome submissions.
A proteome FASTA with more than half its records composed of at least 90% A, C, G, T, U or N returns
`400 nucleotide_sequence`. In accepted proteomes those records are counted as `nucleotide_like` and scanned
normally when their lengths qualify.

The proteome limits were benchmarked on the v1.7.0 VPS (3 vCPU, 7.4 GB RAM) with the 1.7.3 image under the
service's allocation (2 CPUs, 6 GB), without TM-helix prediction. Inputs were 100,000 random 400-residue decoys
and E5 reference-set rhodopsins with 3% of residues mutated, so every one is aligned and placed.

| Input | Run time | Peak memory | `verdicts.json` |
|---|---|---|---|
| 100,000 proteins, 10 rhodopsins | 18 s | 1.1 GB | 0.05 MB |
| 500 rhodopsins | 85 s | 1.2 GB | 2.3 MB |
| 1,000 rhodopsins | 167 s | 1.3 GB | 4.7 MB |
| 2,000 rhodopsins | 325 s | 1.3 GB | 9.4 MB |
| 100,000 proteins, 2,000 rhodopsins | 351 s | 1.3 GB | 9.4 MB |

Each protein with a rhodopsin domain adds about 0.16 s. With TMbed for 50 proteins (about 700 s) the largest
accepted proteome job takes about 18 minutes, 58% of the 30-minute job limit. Because one worker serves both
queues, `microrhododb.org` sets `MRDB_PROTEOME_RATE_LIMIT=2`.

## Local identification with the image

```console
$ docker run --rm --platform linux/amd64 -v "$PWD:/work" -w /work --user "$(id -u):$(id -g)" \
    ghcr.io/congjianl/mrdb-identify:2.2.0 my.faa -o v.tsv --json v.json
```

The image holds the v2.2.0 bundle and the pinned tools. `--user` lets the container write into your directory on
Linux. Use `docker run --rm --platform linux/amd64 ghcr.io/congjianl/mrdb-identify:2.2.0 fetch --list` to list
installed bundles. The dataset tag `ghcr.io/congjianl/mrdb-identify:v2.2.0` tracks the latest published package
image for that dataset. Pin the package tag for reproducible identification.

## Running the server

The image runs the server with `mrdb-server`:

```console
$ docker run --rm --platform linux/amd64 -p 127.0.0.1:8000:8000 -v mrdb-jobs:/data \
    ghcr.io/congjianl/mrdb-identify:2.2.0 mrdb-server
$ curl http://127.0.0.1:8000/api/health
```

Settings (environment variables):

| Variable | Default | Meaning |
|---|---|---|
| `MRDB_RELEASE` | `v2.2.0` | release tag of the bundle served (from `MRDB_CACHE`), or a bundle directory |
| `MRDB_CACHE` | `/opt/mrdb/cache` in the image | bundle cache (`mrdb-identify fetch`) |
| `MRDB_DATA` | `/data` | job data, one directory per job |
| `MRDB_THREADS` | 4 (2 in `compose.yaml`) | `--threads` of `mrdb-identify` |
| `MRDB_TM` | `tmbed` | Use CPU TMbed for the identification report, or set to `none` to skip |
| `MRDB_TMBED_MODEL` | `/opt/mrdb/tmbed-model` | Directory of the ProtT5 encoder; the image also reads TMbed's classifier weights from `/opt/mrdb/tmbed-model/cnn`, so mount the model directory there |
| `MRDB_TM_MAX` | 50 | TM-helix predictions per job (first queries with a rhodopsin domain) |
| `MRDB_TM_MAX_LENGTH` | 1500 | longest sequence given a TM-helix prediction (TMbed memory grows with length) |
| `MRDB_TRUSTED_PROXIES` | none | addresses or networks of the reverse proxy; `X-Forwarded-For` counts only from them |
| `MRDB_CORS_ORIGINS` | `https://congjianl.github.io` | origins allowed to call the API cross-origin |
| `MRDB_HOST`, `MRDB_PORT` | `0.0.0.0`, 8000 in the image | listen address |

One worker gives sequence jobs priority after each proteome job. When both queues have jobs, it runs at most
`MRDB_QUEUE_LIMIT + 1` sequence jobs in a row (21 by default) before taking a waiting proteome job. That quota
covers the sequence jobs already in the queue, so each sequence job waits behind at most one proteome job, up to
that job's timeout (30 minutes by default). The status of a waiting sequence job reports `waiting_for_proteome`
while a proteome scan runs. Each job directory holds `status.json` and the
verdicts. Sequence jobs also store `queries.faa`. Proteome jobs retain their summary and result files after the
uploaded FASTA is deleted. Expired jobs are
deleted on startup and every hour. After a restart, queued jobs are queued again, and a job that was running runs once
more (then fails). If the configured bundle changes before a job can finish, the job fails and can be resubmitted.
The status endpoint and `status.json` retain the failure reason, including tool exit status or timeout.
Raw tool diagnostics may contain query data and are discarded. Operators can use a non-confidential reproduction
with the local CLI to inspect tool output.

### With docker compose

`server/compose.yaml` runs the server behind Caddy. Use the [deployment runbook](../MAINTENANCE.md#identification-server)
for the public service. To try the image locally, run from `server/`:

```console
$ MRDB_IMAGE=ghcr.io/congjianl/mrdb-identify:2.2.0 docker compose pull
$ MRDB_IMAGE=ghcr.io/congjianl/mrdb-identify:2.2.0 docker compose up -d --no-build
```

- `identify`: the image, running `mrdb-server` under a minimal init (`init: true`), limited to 2 CPUs and 6 GB of
  memory, with job data in the `jobs` volume. The production VM has 3 vCPUs and 7.4 GB of memory. Set `MRDB_CPUS`
  and `MRDB_THREADS` (both default 2) together when changing the service's allocation.
- `caddy`: automatic HTTPS for `MRDB_SITE_ADDRESS` (default `localhost`, with a local certificate). `/api/*` goes
  to `identify`, `/downloads/*` is served from `MRDB_DOWNLOADS_DIR` with immutable caching, and `/` serves the
  site from the verified Pages artifact in `MRDB_SITE_DIR`. Assets retain the `/MicroRhodoDB/site/` prefix.
  `MRDB_WWW_ADDRESS` redirects to the apex. Request
  bodies are limited at the proxy (1100 KB on `/api/jobs` and 4 KB on other API routes). The proteome endpoint
  enforces its read deadline and upload and decompressed sizes in the application. The proxy's own 413 is
  the server's JSON error `too_large`, with the CORS header for `MRDB_CORS_ORIGIN` (default the GitHub Pages
  mirror). The access log (`caddy_logs` volume) keeps time, client address, method, path (job IDs shortened) and
  status, rotated daily and deleted after 14 days. See `server/Caddyfile`.

### Prepare the TMbed model once

On the VPS, run from the Compose directory. This uses a temporary container and saves the
ProtT5 encoder and five TMbed classifier files in the model directory mounted by the service.

```sh
mkdir -p tmbed-model
docker run --rm -v "$PWD/tmbed-model:/model" python:3.12-slim sh -c '
  set -e
  pip install -q --root-user-action=ignore --index-url https://download.pytorch.org/whl/cpu "torch==2.15.0+cpu"
  pip install -q --root-user-action=ignore "transformers==4.57.6" \
    "tmbed @ https://github.com/BernhoferM/TMbed/archive/8cee893523eb655bc9485c00c65336d27a236191.tar.gz"
  env -u HF_HOME tmbed download --no-use-gpu --model-dir /model
  python -c "import shutil, tmbed; from pathlib import Path; shutil.copytree(Path(tmbed.__file__).parent / \"models/cnn\", \"/model/cnn\", dirs_exist_ok=True)"'
sudo chown -R "$(id -u):$(id -g)" tmbed-model && chmod -R a+rX tmbed-model
```

A temporary container is used because the host Python may lack `pip` in new virtual environments. On the
v1.7.0 VPS (3 vCPU, 7.4 GB RAM) TMbed took about 14 s per protein with 2 CPUs and peaked at about 6.6 GB, hence
`MRDB_TM_MAX=50` and the 30-minute job limit.

Set `MRDB_TMBED_MODEL_DIR` in the Compose environment if you choose a host path other than `./tmbed-model`.
Compose mounts it read-only at `/opt/mrdb/tmbed-model`. Use the same mount for local runs with the image.
Once the service starts, check that `/api/health` reports `"tm_predictor": "TMbed 1.0.2"`.

## Building the image

From the repository root:

```console
$ docker build --platform linux/amd64 -f server/Dockerfile -t mrdb-identify .
```

`workflow/envs/identify.yml` is installed unchanged, then `mrdb-identify`, `microrhododb` and this server (Python
packages pinned in `server/constraints.txt`). The bundles named in `--build-arg MRDB_BUNDLES` (default `v2.2.0`)
are installed with `mrdb-identify fetch`, which checks the pinned SHA-256. Put the archives in `server/bundles/` to
install from local copies; otherwise they are downloaded. `--build-arg MRDB_BUNDLES=` builds without a bundle (as CI
does). The image prebuilds the DIAMOND databases of all five reference sets for each installed release under /opt/mrdb/cache/reference_sets.
The server runs as an unprivileged user with read-only access to them. The image installs TMbed and CPU-only
PyTorch. The model volume supplies the weights at runtime.

The `identify-image.yml` workflow publishes `ghcr.io/congjianl/mrdb-identify:2.2.0` and its dataset tag,
`ghcr.io/congjianl/mrdb-identify:v2.2.0`, when manually run on main. Upload the pinned identification bundle
before dispatching the workflow.

## Tests

```console
$ python -m pytest tests/test_identify_server.py       # no tools or bundle needed
$ MRDB_BUNDLE_ARCHIVE=…/mrdb-identify-bundle_v2.2.0.tar.gz python -m pytest tests/test_identify_server_e2e.py
```

Both need the packages of `server/pyproject.toml` (`pip install -c server/constraints.txt "./server[test]"`); the
end-to-end test also needs the pinned tools. CI (`.github/workflows/identify-image.yml`) builds the image without a
bundle and runs the server tests inside it.
