<!--
SPDX-FileCopyrightText: 2026 Oleksiy Antonov
SPDX-License-Identifier: Apache-2.0
-->

# Development workflow

Develop on the persistent `dev` branch and merge reviewed, checked changes
into the protected default branch, `main`, through a pull request. Merging a
pull request does not publish the package or documentation; publication is a
separate release process, started manually from a release tag, described in
[Versioning and releases](versioning.md).

## Branch workflow

Keep `main` as the default branch. The active `protect_main` ruleset requires
pull requests and passing checks, blocks force-pushes and deletion, and has no
bypass actors. Keep `dev` as a long-lived branch and protect it from deletion
with a separate active ruleset targeting only `refs/heads/dev`, with no
bypass actors. Automatically delete temporary PR head branches after merge;
the deletion rule preserves `dev`.
Dependabot version-update PRs target `dev`; promote them to `main` through
the normal `dev` → `main` pull request after review and validation.

Start work from the latest `dev`:

```bash
git switch dev
git pull --ff-only origin dev
```

Commit and push changes to `origin/dev`, then open a pull request with base
`main` and compare `dev`.

## Pull-request requirements

The `main` ruleset requires these GitHub Actions checks:

- `ci / lint`
- `ci / test (ubuntu-latest)`
- `ci / build`
- `ci / Build documentation`

The jobs come from the reusable workflows of
[belaypin](https://github.com/OleksiyAntonov/belaypin), pinned to a release
tag; GitHub names each check `<caller job> / <job>`. The `build` job runs
after `lint` and `test`. The PR branch must be up to date
with `main` before it can merge. The ruleset requires zero approving reviews
and does not require Code Owner approval, so solo development is supported.
Code scanning results and Code Quality are also enforced by the ruleset; the
configured thresholds are high-or-higher security alerts and errors,
respectively. Copilot code review is not automatic; request it manually on a
PR when needed.

Merge the PR with **Create a merge commit**, keeping the `dev` tip as an
ancestor of `main`. Although the ruleset permits other merge methods, this
workflow uses a merge commit so `dev` can be fast-forwarded after the merge.
After the PR is merged, update the persistent branch:

```bash
git switch dev
git fetch origin
git merge --ff-only origin/main
git push
```

## Checks versus publication

The CI workflow runs lint, tests, and package build for pull requests and
pushes to `main`. The Docs workflow builds the documentation for pull
requests and pushes to `main`, but does not deploy it.

Only the manually started **Release** workflow from a valid `vX.Y.Z` tag on
`main` publishes. It builds the package and documentation from the tagged
commit, publishes the package to PyPI, then deploys that build of the
documentation to GitHub Pages. The documentation title uses the same version
as the tag. Run TestPyPI first, then Release from the same tag; follow the
[release procedure](versioning.md) for tag checks, version updates, and
post-release verification.
