<!--
Copyright (c) Silex Data Solutions
SPDX-FileCopyrightText: Silex Data Solutions
SPDX-License-Identifier: Apache-2.0
-->

# silexdata.aap collection

[![Lint](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/lint.yml/badge.svg?branch=main)](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/lint.yml)
[![Nox](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/nox.yml/badge.svg?branch=main)](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/nox.yml)
[![Docs](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/docs.yml/badge.svg?branch=main)](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/docs.yml)
[![Coverage](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/coverage.yml/badge.svg?branch=main)](https://github.com/SilexDataTeam/silexdata.aap/actions/workflows/coverage.yml)
[![Coverage Report](https://img.shields.io/endpoint?url=https://silexdatateam.github.io/silexdata.aap/coverage/coverage-badge.json)](https://silexdatateam.github.io/silexdata.aap/coverage/)

Ansible collection extending Red Hat Ansible Automation Platform content (Private Automation Hub maintenance and more).

This repository contains the `silexdata.aap` Ansible Collection.

## Code of Conduct

We follow [Ansible Code of Conduct](https://docs.ansible.com/ansible/latest/community/code_of_conduct.html) in all our interactions within this project.

If you encounter abusive behavior violating the [Ansible Code of Conduct](https://docs.ansible.com/ansible/latest/community/code_of_conduct.html), please refer to the [policy violations](https://docs.ansible.com/ansible/latest/community/code_of_conduct.html#policy-violations) section of the Code of Conduct for information on how to raise a complaint.

## Requirements

- ansible-core 2.16 or later.
- The [`ansible.hub`](https://galaxy.ansible.com/ui/repo/published/ansible/hub/) collection, 1.1.0 or later.
  `ansible-galaxy` installs it with this collection. The modules reuse its connection options and authentication.
- Private Automation Hub 4.11 (Ansible Automation Platform 2.6) or later, reached directly or through the AAP
  gateway. Tested with 4.11 (AAP 2.6) and 4.12 (AAP 2.7); a 4.12 hub connected to a gateway accepts requests only
  through the gateway. No third-party Python libraries are needed.

## Included content

Modules for Private Automation Hub maintenance that `ansible.hub` does not provide:

| Module | Does |
| --- | --- |
| `silexdata.aap.ah_ee_repository_retention` | Sets how many versions execution environment repositories keep (`retain_repo_versions`). |
| `silexdata.aap.ah_ee_image_prune` | Removes untagged images from pushed execution environment repositories. |
| `silexdata.aap.ah_orphan_cleanup` | Deletes orphaned content and stored files hub-wide. |
| `silexdata.aap.ah_repair` | Verifies every stored file and downloads damaged ones again where it can. |

They take the same connection options as `ansible.hub` (`ah_host`, `ah_token`, `ah_username`, `ah_password`,
`validate_certs`, and their `aap_*` aliases). Behind the AAP gateway, `ah_token` may be a gateway OAuth2 token.
Orphan cleanup and repair need a hub superuser.

Long-running work runs in pulp tasks, which the modules follow with short status requests, so no request
stays open long enough to hit a proxy timeout such as an OpenShift route's.

### Reclaiming space

Remove what is no longer needed, then delete the content nothing refers to any more. The `hub` action group
extends `ansible.hub`'s, so one `module_defaults` entry covers both collections:

```yaml
- name: Reclaim Private Automation Hub storage
  hosts: localhost
  gather_facts: false
  module_defaults:
    group/silexdata.aap.hub:
      ah_host: https://aap.example.com
      ah_token: "{{ aap_token }}"
  tasks:
    - name: Keep the latest version and two older ones of every execution environment repository
      silexdata.aap.ah_ee_repository_retention:
        retain_repo_versions: 2

    - name: Remove untagged images
      silexdata.aap.ah_ee_image_prune:

    - name: Delete the content no repository version holds any more
      silexdata.aap.ah_orphan_cleanup:
        orphan_protection_time: 0
```

See the [collection documentation](https://silexdatateam.github.io/silexdata.aap/) for every option and return value.

## Documentation

The full collection documentation (module/plugin reference, generated with `antsibull-docs`) is published on
[GitHub Pages](https://silexdatateam.github.io/silexdata.aap/).

The [interactive, line-by-line test coverage report](https://silexdatateam.github.io/silexdata.aap/coverage/) is
published alongside it, reflecting the latest merge to `main`.

## Using this collection

You must install this collection from [Ansible Galaxy](https://galaxy.ansible.com/ui/repo/published/silexdata/aap/) using the `ansible-galaxy` command-line tool, regardless of your Ansible installation type:

```shell
ansible-galaxy collection install silexdata.aap
```

You can also include it in a `requirements.yml` file and install it via `ansible-galaxy collection install -r requirements.yml` using the format:

```yaml
collections:
- name: silexdata.aap
```

Note that if you install the collection manually, it will not be upgraded automatically. To upgrade the collection to the latest available version, run the following command:

```bash
ansible-galaxy collection install silexdata.aap --upgrade
```

You can also install a specific version of the collection, for example, if you need to downgrade when something is broken in the latest version (please report an issue in this repository). Use the following syntax where `X.Y.Z` can be any [available version](https://galaxy.ansible.com/ui/repo/published/silexdata/aap/):

```bash
ansible-galaxy collection install silexdata.aap:==X.Y.Z
```

See [Ansible Using collections](https://docs.ansible.com/ansible/latest/user_guide/collections_using.html) for more details.

## Contributing to this collection

All types of contributions are very welcome.

Every change goes through a pull request: branch from an up-to-date `main`,
commit with [Conventional Commits](https://www.conventionalcommits.org/)
messages, add or extend a changelog fragment under `changelogs/fragments/`,
and open a PR. It merges once every required check has passed; nobody pushes
to `main` directly. Merging never publishes anything below 1.0.0 - the first
release is cut deliberately by a `major_changes` fragment. The full procedure
is in `.claude/rules/workflow.md`.

You can find more information in the [developer guide for collections](https://docs.ansible.com/ansible/devel/dev_guide/developing_collections.html#contributing-to-collections), and in the [Ansible Community Guide](https://docs.ansible.com/ansible/latest/community/index.html).

### Running tests

See [here](https://docs.ansible.com/ansible/devel/dev_guide/developing_collections.html#testing-collections).

## Collection maintenance

To learn how to maintain / become a maintainer of this collection, refer to:

- [Maintainer guidelines](https://github.com/ansible/community-docs/blob/main/maintaining.rst).

It is necessary for maintainers of this collection to be subscribed to:

- The collection itself (the `Watch` button → `All Activity` in the upper right corner of the repository's homepage).

## Publishing New Version

See the [Releasing guidelines](https://github.com/ansible/community-docs/blob/main/releasing_collections.rst) to learn how to release this collection.

## Release notes

See the [changelog](https://github.com/SilexDataTeam/silexdata.aap/blob/main/CHANGELOG.md).

## More information

- [Ansible Collection overview](https://github.com/ansible-collections/overview)
- [Ansible User guide](https://docs.ansible.com/ansible/latest/user_guide/index.html)
- [Ansible Developer guide](https://docs.ansible.com/ansible/latest/dev_guide/index.html)
- [Ansible Community code of conduct](https://docs.ansible.com/ansible/latest/community/code_of_conduct.html)

## Licensing

This collection is licensed under the **Apache License, Version 2.0** by
default - see [COPYING](COPYING) - with the exceptions below, each declared in
the file's own SPDX header. The full license texts are under [LICENSES/](LICENSES).

| Path | License |
| --- | --- |
| plugin code in `plugins/` (modules, doc_fragments, `module_utils`, ...) | `GPL-3.0-or-later` |
| unit tests that import it, under `tests/unit/` | `GPL-3.0-or-later` |
| everything else | `Apache-2.0` |

Plugin code is GPL-3.0-or-later because Ansible requires it for plugins that
run inside the controller, and ansible-test requires it for modules.
`module_utils` would normally be BSD-2-Clause, but this collection's builds on
`ansible.hub`'s, which are GPL-3.0-or-later.

Contributions are accepted under these same terms. Before changing any license
header, read `.claude/rules/licensing.md` - in particular, code adapted from
another project keeps its original license and attribution.

Run `nox -e license-check` to verify compliance.
