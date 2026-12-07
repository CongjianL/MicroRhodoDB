Identification bundle archives for the container build (`server/Dockerfile`).

Put `mrdb-identify-bundle_<tag>.tar.gz` here to install a bundle from a local copy instead of downloading it. Either
way `mrdb-identify fetch` checks the archive against the SHA-256 pinned in `src/microrhododb/identify/bundles.json`.
The archives are not committed (`.gitignore`).
