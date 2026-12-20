# Bioconda recipe for `mrdb-identify`

The recipe installs the standalone CLI with HMMER 3.4, DIAMOND 2.1.10, MAFFT 7.526
and EPA-ng 0.3.8. MAFFT 7.526 comes from conda-forge. See the
[CLI README](../../identify/README.md) for bundle setup and optional TM-helix prediction.

## Submit the recipe

1. Publish `mrdb-identify` on PyPI from a revision that includes `mrdb-identify --version`.
   Download the published source distribution and compute its digest with
   `shasum -a 256 mrdb_identify-1.7.3.tar.gz`. Update `version` if the release
   version changed, replace the local checksum in `meta.yaml` with the published
   digest. `extra.recipe-maintainers` lists `CongjianL`.
2. Fork [bioconda-recipes](https://github.com/bioconda/bioconda-recipes), clone
   your fork, and copy `packaging/bioconda/mrdb-identify/` from this repository to
   `recipes/mrdb-identify/` in the fork.
3. Run the Bioconda linter from the fork root and open a PR against `bioconda/bioconda-recipes`.

   ```sh
   bioconda-utils lint recipes/ config.yml --packages mrdb-identify
   ```

   See [Bioconda's contribution workflow](https://bioconda.github.io/contributor/workflow.html)
   for the review and build checks.

Version 1.7.3 was submitted as [bioconda-recipes#73456](https://github.com/bioconda/bioconda-recipes/pull/73456)
with the digest of the published sdist.

## Update the recipe

For a new upstream release, update `version` and `source.sha256` from the published
PyPI sdist and reset `build.number` to `0`. Match the Python range and dependencies
to `identify/pyproject.toml` and the command-line tool versions to `PINNED_TOOLS` in
`identify/src/mrdb_identify/cli.py`. Lint and build the updated recipe before opening
a PR. Increment `build.number` for recipe changes that rebuild the same upstream version.

Before publication, build a source archive with
`python -m build --sdist --outdir work/bioconda/sdist identify/`. In a temporary copy
of the recipe, set `source.url` to the local archive's absolute `file://` URL and set
`source.sha256` to its digest. Build and run the recipe's tests with
`conda build /path/to/temporary/recipe --no-anaconda-upload --override-channels -c conda-forge -c bioconda`.

Version 2.1.0 is not on PyPI yet, so `meta.yaml` still has 1.7.3. Change `version` and `source.sha256` after 2.1.0 is published.
