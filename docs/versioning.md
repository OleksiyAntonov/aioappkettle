<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Versioning

This page defines how the `aioappkettle` library is versioned and released.
Consumers should pin an exact library release (`aioappkettle==X.Y.Z`).

## Version location

The single version source is `__version__` in
`src/aioappkettle/__init__.py`. The package build (`pyproject.toml`) and
documentation read it from there. The changelog is `CHANGELOG.md`.

Versions use [Semantic Versioning](https://semver.org/) in the form
`MAJOR.MINOR.PATCH` without pre-release or development suffixes, starting at
`0.1.0`.

## Which part to bump

| Part | Meaning |
| --- | --- |
| MAJOR | Incompatible public API change |
| MINOR | New backwards-compatible API or protocol support |
| PATCH | Bug fix without API change |

While the version is below `1.0.0`, breaking changes bump MINOR instead of
MAJOR. A changed requirement in `requirements.json` is part of the release
that ships it.

## Changelog flow

The initial implementation leaves *Unreleased* empty. After that baseline,
add user-visible changes to the *Unreleased* section of `CHANGELOG.md`. A
bump turns those entries into a section
`## [X.Y.Z] - YYYY-MM-DD` (local date) and leaves an empty *Unreleased*
section above it. Released sections are listed newest first.

## Make targets

| Target | Effect |
| --- | --- |
| `make version-show` | Print the version |
| `make version-check` | Fail on an invalid version or a changelog whose newest released section differs from the current version |
| `make version-major`, `-minor`, `-patch` | Bump the version and release the changelog |
| `make version-bump PART=major\|minor\|patch` | Parameterised form of the targets above |

`make version-check` is part of `make check` and CI. A bump refuses to run
when the repository is inconsistent or the *Unreleased* section is empty. It
only edits files: run `make traceability` and `make check`, review the diff,
then commit and tag yourself; the targets never commit, tag or push.

## Releases

Publishing is a manual, two-stage process. A release tag only records the
released state of `main`; it publishes nothing by itself.

### Tag the release

1. Review the [live verification record](live-verification.md) against the
   [traceability matrix](requirements/traceability.md). If any requirement
   lacks evidence, stop the release; tests cannot replace an outstanding
   owner-run check. Add changelog entries, bump the version (`make
   version-patch`, `version-minor` or `version-major`), then run:

   ```bash
   make traceability
   make check
   uv run belaypin trace --require-verified
   ```

   Commit the checked release candidate. Before protection is enabled, you
   can push it to `main` yourself. Once `main` is protected, merge the change
   into `main` by pull request and wait for its required checks.
2. Update the local `main` and check that it equals `origin/main`:

   ```bash
   git switch main
   git pull --ff-only
   git status        # "up to date with 'origin/main'", nothing to commit
   make version-show # aioappkettle X.Y.Z
   ```

3. Create an annotated tag on that commit and push only the tag:

   ```bash
   git tag -a vX.Y.Z -m "aioappkettle X.Y.Z"
   git push origin vX.Y.Z
   ```

Never move or reuse a published tag; release a new version instead.

### Publish

Both publishing workflows start manually: *Actions → TestPyPI* or
*Actions → Release → Run workflow*, with **Use workflow from** set to
*Tags → vX.Y.Z*. Before building, they stop unless

- the run uses a tag, not a branch;
- the tagged commit is contained in `main`;
- the tag equals `v` plus `__version__`;
- the tag is the highest `vX.Y.Z` tag of the repository
  (`git tag --list | belaypin version release-tag vX.Y.Z`).

They then check the version and run tests. Both workflows refuse stale
traceability output or any library requirement not marked `Verified`.
The production workflow uses the belaypin reusable release build, which runs
`make check` (including the Python distributions and the documentation)
before publishing. The PyPI job stays in `release.yml`, because PyPI Trusted
Publishing does not accept reusable workflows; approval of its `pypi`
environment gates PyPI, the GitHub release and GitHub Pages. The
documentation title shows `vX.Y.Z`, which is checked against the tag. A PR
or a merge to `main` may build the docs for validation but does not deploy
them.

| Workflow | Environment | Target |
| --- | --- | --- |
| `.github/workflows/testpypi.yml` | `testpypi` | [TestPyPI](https://test.pypi.org/project/aioappkettle/) only; no GitHub release |
| `.github/workflows/release.yml` | `pypi`, then `github-pages` | [PyPI](https://pypi.org/project/aioappkettle/), a GitHub release and [GitHub Pages](https://oleksiyantonov.github.io/aioappkettle/) |

Test a tag on TestPyPI first, then publish the same tag to PyPI. Each index
accepts a version only once; bump the version to publish again. Install a
test release with:

```bash
pip install --index-url https://test.pypi.org/simple/ aioappkettle==X.Y.Z
```

Consumers update their pin separately.

After Release succeeds, verify the package on PyPI, the assets attached to
the GitHub release, and the same `vX.Y.Z` on the documentation site. If PyPI
succeeded but Pages or the GitHub release job failed, fix the deployment
configuration and **re-run failed jobs** on the same Actions run. Do not start
a fresh publish of the already uploaded version.

### Repository settings

Trusted publishing uses no tokens. Configure once per index and keep the
settings in sync with the workflows:

1. **Trusted publisher.** On test.pypi.org and pypi.org (separate
   accounts): *Account settings → Publishing → Add a new pending
   publisher → GitHub*, with owner `OleksiyAntonov`, repository
   `aioappkettle`, workflow `testpypi.yml` or `release.yml` and environment
   `testpypi` or `pypi` respectively.
2. **Environment rule.** On GitHub: *Settings → Environments →* `testpypi`
   (and `pypi`) *→ Deployment branches and tags → Selected branches and
   tags → Add deployment branch or tag rule*, ref type **Tag**, pattern
   `v*`. Runs from a branch then cannot use the environment.
3. **Release approval.** `pypi` has the maintainer as *Required reviewer*
   and **Allow administrators to bypass configured protection rules** off.
   Every Release run waits for *Review deployments → Approve and deploy*
   before the PyPI upload; the GitHub release and Pages follow only after it.
4. **Tag protection.** *Settings → Rules → Rulesets → New tag ruleset*:
   enforcement **Active**, target pattern `v*`, rules **Restrict updates**
   and **Restrict deletions** (keep **Restrict creations** off so you can
   still create tags, or add yourself to the bypass list). Published tags
   then cannot be moved or deleted.
5. **GitHub Pages.** Before running the first tag-based release, set
   *Settings → Pages → Build and deployment → Source* to **GitHub Actions**.
   In *Settings → Environments → github-pages*, choose **Selected branches and
   tags**, add a **Tag** rule `v*`, and remove the `main` branch rule. An
   environment restricted to `main` blocks deployments from release tags.

GitHub's environment rule accepts any matching tag; the workflows' tag
check enforces that only the latest release tag on `main` is published.

For the protected-branch, persistent `dev` branch, and pull-request workflow,
see the [development workflow](development.md).
