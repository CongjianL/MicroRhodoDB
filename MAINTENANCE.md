# Maintenance, hosting and sustainability

This file states how MicroRhodoDB is kept up to date and what happens if maintenance stops. Decided by the lead
maintainer on 2026-10-24.

## Maintainers and contact

- Lead maintainer: CongJian Li (GitHub `CongjianL`)
- Contact: GitHub issues on `CongjianL/MicroRhodoDB` are the only support channel; there is no e-mail contact.
- Issues and data corrections: GitHub issues on `CongjianL/MicroRhodoDB`

## Update cadence

- **Corpus updates:** irregular, best effort: there is no fixed schedule; a new corpus release is made when
  resources allow. Each update re-retrieves PF01036/PF18761 proteins, records the UniProtKB release and retrieval date per
  record (`sequence_source.source_release`), and reports InterPro counts with retrieval dates.
- **Curation updates:** literature-driven E1 changes and error corrections reported by users are batched into
  the next minor release. Every curator decision is recorded with decider and date in the release database.
- **Versioning:** `microrhododb` 2.2.0 reads the v2.2.0 database and opens v2.0.x and v2.1.0 files. `mrdb-identify` 2.2.0
  uses the v2.2.0 bundle by default. Released databases are immutable. Dataset
  corrections go into a new release with a `CHANGELOG.md` entry.

## Release date (release step)

A dataset release is dated by the day it is published, not by the day its database was built. The database keeps
its build date in `release_metadata.release_date` (2026-12-13 for v2.0.0, 2026-12-17 for v2.0.1, 2026-12-20 for v2.1.0, 2026-12-22 for v2.2.0). The database is not rebuilt to change
that date, so every SHA-256 pin stays valid. The website shows the publication day as the release date and the
build date as "Database built".

Until publication, `CITATION.cff` `date-released` holds the database build date as a placeholder. The website
exporter copies `CITATION.cff` `date-released` into the release date and accepts any real date that is not earlier
than the build date. Production deployment stays blocked until the dates agree (release gate MD-2).

On publication day:

1. Set `CITATION.cff` `date-released`, `.zenodo.json` `publication_date` and the date of the `CHANGELOG.md` entry
   (`## [<version>] - YYYY-MM-DD`) to that day. Also update `.zenodo.json` `version` and `title` for the release;
   MD-2 checks only the date.
2. Commit these changes.
3. Publish the GitHub Release on the same UTC day. MD-2 compares the three dates with the date of the Release's
   `published_at` in UTC. If `releases/v<version>/` is in the repository, the `**Release date:**` line of its
   release notes must name the same day.
4. Export the website data from that commit, so that the site shows the publication day.

## Identification bundles (release step)

Every dataset release gets an identification bundle (`docs/adr/0002-online-identification-server.md`). After the
release database is final:

1. `python tools/build_identify_bundle.py releases/v<version> --pin` writes
   `work/identify_bundles/mrdb-identify-bundle_v<version>.tar.gz` and records its size and SHA-256 in
   `identify/src/mrdb_identify/bundles.json`. Build with the `workflow/envs` environment: another SQLite version may
   write the slim database with other bytes.
   A v2 release is built from its core file with the frozen v1.7.0 scorer, which the tool takes by itself.
   Its bundle holds the current calls (not those of the v1.7.0 compatibility views) and has format 1.1.0, which
   `mrdb-identify` 1.7.3 and earlier refuse. 2.1.0 is the first version that reads it and pins it.
2. Run `pytest tests/test_identify_bundle.py tests/test_identify_wheel.py`, and for a v2 release
   `MRDB_IDENTIFY_GATE=1 MRDB_DB220=<core file> pytest tests/test_identify_bundle_v2.py`, which also identifies every
   record against the bundle and fails if the core file or a pinned tool is missing.
3. Attach the archive to the release's GitHub Release and list it in `BINARIES.md`.

For each release, run `mrdb-identify reference-sets --release v<version> --export work/reference_sets`.
DIAMOND builds reference databases on first use. Set `MRDB_REFSET_CACHE` to choose the writable cache. The image
prebuilds the same databases in `$MRDB_CACHE/reference_sets`, where jobs have read-only access.
Record FASTA counts, sizes and hashes in `BINARIES.md` and mirror the FASTAs and their checksum sidecars with the bundle.

Before tagging, `MRDB_IDENTIFY_ENV_SOLVE=1 pytest tests/test_identify_env.py` checks that
`workflow/envs/identify.yml` still resolves on linux-64.

## Publishing the identification package and image

Starting with `microrhododb` 2.0.0, the two packages have independent versions.
The `microrhododb[identify]` extra pins the current `mrdb-identify` version from `identify/pyproject.toml`.

Configure the `pypi` (microrhododb) and `pypi-mrdb-identify` (mrdb-identify) environments in GitHub under **Settings → Environments** and restrict deployments to `main`.
On pypi.org, add a GitHub Trusted Publisher under **Publishing** for each project. For a first release, use a pending publisher with its exact distribution name. Use GitHub owner `CongjianL`, repository
`MicroRhodoDB`, workflow `publish-pypi.yml`, and the corresponding environment above. The publishing job gets a short-lived
credential through GitHub OIDC. [PyPI Trusted Publishing setup](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
The `microrhododb` publisher was set up on 2026-12-09 and 1.7.2 was its first upload. The `mrdb-identify`
publisher was added on 2026-12-15 and 1.7.3 was its first upload. If the publishing job fails with
`invalid-publisher`, compare the publisher on pypi.org with the claims printed in the job log (owner, repository,
workflow file name and environment); a publisher saved with the wrong owner must be deleted and added again.

After release approval and merge, upload the release's bundle and reference sets using the commands in [BINARIES.md](BINARIES.md#identification-bundles).
Dispatch the image workflow from `main`. Once Trusted Publishing is configured, run the PyPI workflow
only for packages with a new version. Publish `mrdb-identify` before `microrhododb`, whose `identify` extra pins it. The
image build downloads the pinned bundle, so upload the bundle first. Then update the Bioconda recipe
(`packaging/bioconda/README.md`): until it has 2.2.0, a Conda installation cannot fetch the v2.2.0 bundle.

```bash
gh workflow run identify-image.yml --ref main -R CongjianL/MicroRhodoDB
gh workflow run publish-pypi.yml --ref main -R CongjianL/MicroRhodoDB -f package=mrdb-identify
gh workflow run publish-pypi.yml --ref main -R CongjianL/MicroRhodoDB -f package=microrhododb
```

After the first image push, set the `mrdb-identify` package visibility to **Public** in GitHub's package
settings. If GHCR accepts the image layers but denies the tag push, check for the tag and retry the failed
publishing job once. The server pins `ghcr.io/congjianl/mrdb-identify:2.2.0`. The moving dataset tag
`ghcr.io/congjianl/mrdb-identify:v2.2.0` follows package releases for that dataset.

## Hosting

| Component | Location | Term |
|---|---|---|
| Source, flat files, browser | GitHub repository `CongjianL/MicroRhodoDB` | while the account exists |
| Browser and identification API | https://microrhododb.org/ | renew the domain registration and VPS service |
| Browser mirror | GitHub Pages, https://congjianl.github.io/MicroRhodoDB/site/ | while the GitHub account and GitHub Pages remain available |
| Release databases and archives | GitHub Release assets | while the account exists; no archival deposit with a DOI exists yet |

The website is static and can be served by any static host. The identification build uses the API on
`microrhododb.org` when served from the primary website or the Pages mirror.

## Identification server

The US VPS (`vps` SSH alias, `licj@66.42.108.93`) runs Ubuntu 26.10 and has 3 vCPUs, 7.4 GB of RAM and
218 GB free at setup. The Compose identification service uses 2 CPUs and up to 6 GB of RAM.

### One-time TMbed model setup

From `~/mrdb` on the VPS, run the [TMbed model setup commands](server/README.md#prepare-the-tmbed-model-once)
to download the ProtT5 encoder and copy the TMbed classifier weights into `~/mrdb/tmbed-model`. Compose mounts
that directory read-only. Set `MRDB_TMBED_MODEL_DIR` in `~/mrdb/.env` if the weights are stored elsewhere.
After starting the service, check `tm_predictor` in `/api/health` for the installed TMbed version. A null value
means jobs are still accepted when the identification bundle is available, with TM prediction reported as `not_run`
for eligible queries.

### One-time DNS and host setup

In Cloudflare DNS, set a **DNS only** (grey cloud) A record for `microrhododb.org` pointing to
`66.42.108.93` and a DNS-only CNAME for `www.microrhododb.org` pointing to `microrhododb.org`.
Leave AAAA records absent while the VPS has no IPv6. This gives Caddy direct access to HTTP-01 validation
and lets users in mainland China connect directly to the VPS. Confirm DNS from the Mac:

```bash
dig +short microrhododb.org A
dig +short www.microrhododb.org A
dig +short microrhododb.org AAAA
dig +short www.microrhododb.org AAAA
```

Both A lookups should include `66.42.108.93`, and neither AAAA lookup should include an IPv6 address. The
`www` lookups can also show the CNAME. If a local proxy substitutes a synthetic address, check the public
answer with DNS over HTTPS:

```bash
curl -fsS 'https://dns.google/resolve?name=www.microrhododb.org&type=A' | jq -r '.Answer[].data'
```

An operator with VPS sudo access logs in using `ssh -t vps` and runs:

```bash
uname -m                         # the published image requires x86_64
sudo apt update
sudo apt install -y ca-certificates curl rsync
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
. /etc/os-release
printf 'Types: deb\nURIs: https://download.docker.com/linux/ubuntu\nSuites: %s\nComponents: stable\nArchitectures: %s\nSigned-By: /etc/apt/keyrings/docker.asc\n' \
  "${UBUNTU_CODENAME:-$VERSION_CODENAME}" "$(dpkg --print-architecture)" \
  | sudo tee /etc/apt/sources.list.d/docker.sources >/dev/null
sudo apt update
sudo apt install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo ufw allow 80,443/tcp
sudo ufw status
sudo usermod -aG docker licj
exit
```

Open a new SSH session so the Docker group takes effect. The provisioning commands use Docker's apt
repository. [Docker Engine on Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

```bash
ssh vps 'docker version && docker compose version'
```

### Deploy the verified site, bundles and image

Run these commands from the release checkout on the Mac. Use the `mrdb-site.tar.gz` and its checksum from the
verified `mrdb-site-release-<source-sha>` artifact of a `deploy-site` run. The artifact is available once
the build job succeeds. GitHub Pages serves that build after the `github-pages` environment reviewer approves
the deployment. Substitute that run's ID and source commit when prompted.

```bash
gh run list --workflow deploy-site.yml --branch main -R CongjianL/MicroRhodoDB
printf 'Deploy-site run ID with a successful build: '
read -r run_id
printf 'Website source commit (40 hexadecimal characters): '
read -r site_sha
record=$(mktemp -d)
gh run download "$run_id" -R CongjianL/MicroRhodoDB -n "mrdb-site-release-$site_sha" -D "$record"
(cd "$record/release" && shasum -a 256 -c mrdb-site.tar.gz.sha256)
artifact="$record/extracted"
mkdir "$artifact"
tar -xzf "$record/release/mrdb-site.tar.gz" -C "$artifact"
python web/scripts/verify_site_artifact.py "$artifact" --repo . --expect-commit "$site_sha" --require-clean
```

A 1.7.3 server writes verdict schema 1.2.0, which websites built before 1.7.3 refuse. Deploy the website (on the
VPS and the GitHub Pages mirror) together with or before the 1.7.3 server, never after it. The 1.7.3 website works
with an older server and shows the reference-set options once the server's health lists the reference sets.
Likewise a 2.2.0 server and mrdb-identify 2.2.0 write verdict schema 1.3.0 (hint note `not_a_member`), which websites
built before 2.2.0 refuse.
The website and server of a dataset release must change together: each refuses the other's release (v2.1.0 before, v2.2.0
after; v1.7.0 before v2.1.0). Results
of v1.7.0 jobs still stored on the server can then no longer be opened on the website; they expire after 7 days.
Before deploying, upload the v2.2.0 bundle and reference-set FASTAs, and the v1.7.0 record metadata TSV, structure index TSV,
experimental structures archive and AlphaFold fetch script with their SHA-256 sidecars to GitHub Releases
and the download mirror. See `BINARIES.md` for the checksums and upload commands.

Deploy under `/home/licj/mrdb` so `licj` can copy files and run Compose over SSH without sudo. The VPS pulls
the public image anonymously. Keep GitHub authentication on the Mac. The site directories are keyed by verified
source commit so a rollback can remount a previous artifact.

```bash
ssh vps 'mkdir -p ~/mrdb/sites ~/mrdb/downloads/v1.6.2 ~/mrdb/downloads/v1.7.0 ~/mrdb/downloads/v2.1.0 ~/mrdb/downloads/v2.2.0'
ssh vps "mkdir -p ~/mrdb/sites/$site_sha"
rsync -a "$artifact/" "vps:mrdb/sites/$site_sha/"
ssh vps "cd ~/mrdb/sites/$site_sha && sha256sum -c SHA256SUMS"

bundles=/Volumes/LexarSSD/projects/MicroRhodoDB/work/bundles
for tag in v1.6.2 v1.7.0; do
  rsync -a "$bundles/mrdb-identify-bundle_$tag.tar.gz" "vps:mrdb/downloads/$tag/"
done
rsync -a /Volumes/LexarSSD/projects/MicroRhodoDB/work/release-v2.2.0/identify/mrdb-*_v2.2.0* vps:mrdb/downloads/v2.2.0/
ssh vps 'cd ~/mrdb/downloads && sha256sum v*/mrdb-identify-bundle_*.tar.gz'
# Compare the hashes with BINARIES.md.

scp server/compose.yaml server/Caddyfile vps:mrdb/
ssh vps "cat > ~/mrdb/.env" <<EOF
MRDB_IMAGE=ghcr.io/congjianl/mrdb-identify:2.2.0
MRDB_RELEASE=v2.2.0
MRDB_SITE_ADDRESS=microrhododb.org
MRDB_WWW_ADDRESS=www.microrhododb.org
MRDB_SITE_DIR=./sites/$site_sha
MRDB_DOWNLOADS_DIR=./downloads
EOF
ssh vps 'cd ~/mrdb && docker compose config -q && docker compose pull && docker compose up -d --no-build'
```

Caddy serves the verified site at the apex, keeps its CSP meta tag and serves its assets under
`/MicroRhodoDB/site/`. It adds the headers in `server/Caddyfile`. It serves bundles under
`/downloads/<release-tag>/<asset>` with immutable caching and redirects `www` to the apex. Caddy proxies
`/api/*` on the same origin. The Pages mirror's origin `https://congjianl.github.io` is allowed by CORS.

```bash
ssh vps 'cd ~/mrdb && docker compose ps'
curl --retry 10 --retry-all-errors --retry-delay 5 -fsS https://microrhododb.org/api/health
curl -fsSI https://www.microrhododb.org/
curl -fsSI https://microrhododb.org/downloads/v2.2.0/mrdb-identify-bundle_v2.2.0.tar.gz
curl -fsS -D - -o /dev/null -H 'Origin: https://congjianl.github.io' https://microrhododb.org/api/health
python web/scripts/site_rollback.py verify-served \
  --base https://microrhododb.org/MicroRhodoDB/ --sums "$artifact/SHA256SUMS"
```

Health should show `"accepting_jobs": true`, `"release_tag": "v2.2.0"` and `"package_version": "2.2.0"`.
Check the manifest SHA-256 against [BINARIES.md](BINARIES.md#identification-bundles). The `www` redirect should
point to `https://microrhododb.org/`. The final API request should return
`Access-Control-Allow-Origin: https://congjianl.github.io`.

### Update and rollback

Stage the new verified site and any new bundle using the preceding copy and SHA-256 commands. A dataset change
requires matching `MRDB_RELEASE`, the image's installed bundle, and the site's dataset. Before changing a dataset,
allow outstanding jobs to finish. Save the live settings before editing the image tag, release and site path:

```bash
ssh vps 'cd ~/mrdb && cp .env .env.previous'
scp vps:mrdb/.env ./mrdb-deploy.env
# Edit MRDB_IMAGE, MRDB_RELEASE and MRDB_SITE_DIR in mrdb-deploy.env for this update.
scp ./mrdb-deploy.env vps:mrdb/.env
ssh vps 'cd ~/mrdb && docker compose config -q && docker compose pull && docker compose up -d --no-build'
curl -fsS https://microrhododb.org/api/health
```

If updating the proxy configuration, save the active `compose.yaml` and `Caddyfile` before copying the new
files. Run `ssh vps 'cd ~/mrdb && docker compose up -d --no-build --force-recreate caddy'` after changing
the Caddyfile so the container remounts it. Repeat the site and download checks above after updates.

To roll back an image, dataset or site update, restore the saved settings and keep the existing job volume:

```bash
ssh vps 'cd ~/mrdb && cp .env.previous .env && docker compose pull && docker compose up -d --no-build'
curl -fsS https://microrhododb.org/api/health
```

### Logs, expiry and outages

Jobs expire seven days after submission. The server removes expired job directories on startup and hourly.
The `jobs` volume survives container updates. Caddy's access log retains time, client address, method, path
and status. The path redacts each job ID to its first six characters. The logs omit bodies, headers and
query strings. Caddy rotates the access log daily or at 10 MiB and keeps rotated logs for up to 14 days.

```bash
ssh vps 'cd ~/mrdb && docker compose logs --tail=100 identify caddy'
ssh vps 'cd ~/mrdb && docker compose exec -T caddy tail -n 30 /var/log/caddy/access.log'
```

During an outage, direct users to the [GitHub Pages mirror](https://congjianl.github.io/MicroRhodoDB/site/)
for browsing and downloads. The Identify page checks API health and shows whether the service is available.
Users can [run `mrdb-identify` locally](https://github.com/CongjianL/MicroRhodoDB#identify-your-own-sequences)
to produce TSV for reading and JSON for programs. Local identification can fetch verified bundles from GitHub Releases while the
project mirror is down. Diagnose the failed service using the commands above and roll back a recent update
if needed.

### Renewals

Two paid services keep `microrhododb.org` online. Check both a month before the domain expires (next check:
2027-11-09).

| Service | Provider | Term | What to check |
|---|---|---|---|
| Domain `microrhododb.org` | Spaceship (registrar); DNS on Cloudflare's free plan | registered 2026-12-09, expires **2027-12-09** | auto-renew on, payment card valid, contact email current |
| VPS `vps` (66.42.108.93) | address in Vultr's range; billed monthly | while the account is paid | payment card or prepaid credit, plan price |

Domain: in Spaceship, open **Domain Manager → microrhododb.org**, turn on **Auto-renew** and check the payment
method; **Renew** extends it manually by one or more years. Keep the registrant contact email current: renewal
reminders go there, and an unanswered contact verification email can suspend the domain. Check the expiry date
from any machine:

```bash
curl -fsSL https://rdap.publicinterestregistry.org/rdap/domain/microrhododb.org \
  | python3 -c 'import json,sys; print([e["eventDate"] for e in json.load(sys.stdin)["events"] if e["eventAction"] == "expiration"])'
```

If the domain lapses, `microrhododb.org` stops resolving: the Pages mirror still serves browsing and local
verdict files, but online submission stops on both sites because the mirror calls the same API.

VPS: in the provider's account, check **Billing** for a valid payment method or enough credit. An unpaid
server is suspended and later destroyed, together with `~/mrdb` and the jobs volume; rebuild it with the
steps above (DNS, host setup, deploy).

Nothing else needs renewing. Caddy renews the TLS certificates itself, about every 60 days; keep its data
volume, and look at `docker compose logs caddy` if browsers report a certificate error. Cloudflare DNS (free
plan), GitHub Pages, GHCR and PyPI have no term to renew.

## Funding

No dedicated funding.

## End of life

If active maintenance stops:

1. The final release stays available on GitHub (repository and Release assets) for as long as the account exists.
2. The README will state the date maintenance ended and the last release.
3. There is no named successor or institutional custodian.

Because every release is a self-contained SQLite file plus TSV/FASTA exports and a static browser, the data
remain usable without any running service.
