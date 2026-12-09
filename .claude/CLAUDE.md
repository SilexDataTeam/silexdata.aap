<!--
SPDX-FileCopyrightText: Silex Data Solutions
SPDX-License-Identifier: Apache-2.0
-->

# silexdata.aap

An Ansible collection maintained by Silex Data Solutions.

CI for this repository is **not defined here**. The workflows under
`.github/workflows/` are thin callers; all logic lives in
[silexdata.collection_skeleton](https://github.com/SilexDataTeam/silexdata.collection_skeleton),
which is the single source of truth for collection CI. Fix CI there, not here.

## Rules

@rules/workflow.md
@rules/licensing.md
@rules/testing.md
@rules/ci.md

## Layout

- `plugins/` — modules, lookups, `module_utils/`, `doc_fragments/`
- `tests/unit/` — pytest unit tests
- `tests/integration/targets/` — one target per module, plus the
  `setup_aap` role every other target depends on
- `changelogs/fragments/` — one fragment per PR (CI enforces this)

## This collection

- The `ah_*` modules manage Private Automation Hub, AAP 2.6 (galaxy_ng 4.11)
  and later. They build on `ansible.hub` (a `galaxy.yml` dependency) through
  `plugins/module_utils/ah_pulp.py`, which subclasses its `AHAPIModule`. Reuse
  its options and authentication rather than adding new ones. That
  module_utils file is GPL-3.0-or-later, not BSD-2-Clause, because the code it
  extends is.
- Work that can outlast a proxy's request timeout (the AAP gateway's OpenShift
  route cuts requests off after about 15 s) runs as a pulp task that the module
  polls with short requests. Listings are paged.
- Live integration tests need a hub. Set the `AAP_*` variables that
  `antsibull-nox.toml` maps (see `tests/integration/targets/setup_aap/`), and
  `AAP_ALLOW_CHANGES=true` for the tests that change it. The hidden
  `prepare_aap_images` role pushes the prune tests' images through the
  registry API.

## Local checks

```sh
pre-commit run --all-files     # everything CI's Lint job runs
nox                            # every default antsibull-nox session, as CI's "Run extra sanity tests" job runs them
nox -e license-check           # licensing on its own: reuse lint + antsibull-nox's per-file check
nox -e ansible-test-sanity     # sanity tests locally (CI runs these as a matrix)
```

## Setting up this repository

`/setup-collection-repo` applies the GitHub settings a template copy does not
carry: secrets, Pages, branch protection and required checks. See
`rules/workflow.md`.
