#!/usr/bin/python

# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: ah_ee_repository_retention
short_description: Limit the versions kept by Private Automation Hub execution environment repositories
version_added: 1.0.0
author:
  - Caleb Denney (@cdenney-silex)
description:
  - Sets how many repository versions Private Automation Hub keeps for its container (execution environment)
    repositories, both pushed and synced from a remote registry. This is pulp's C(retain_repo_versions) setting,
    which ansible.hub's modules do not manage for container repositories.
  - Every push, tag change and image removal creates a new repository version, and an old version keeps every image
    it contained in use, so removed images keep their storage until their versions are deleted. Pulp deletes the
    versions beyond the limit as soon as the setting changes, and again whenever a new version is created.
  - Only the repositories whose setting differs are changed, so running the module again reports no change.
options:
  name:
    description:
      - Names of the container repositories to update, as Private Automation Hub lists them, for example
        V(ee-minimal-rhel9) or V(my-namespace/my-ee).
      - Every repository named must exist.
      - When omitted, every container repository is updated, pushed and synced. An empty list updates none.
    type: list
    elements: str
  retain_repo_versions:
    description:
      - Number of older repository versions to keep besides the latest one. Pulp never deletes the latest version,
        which the repository's distribution serves, and does not count it, so V(2) keeps three versions.
      - V(0) keeps every version, the setting of a new repository, as in C(ansible.hub.collection_repository).
    type: int
    required: true
extends_documentation_fragment:
  - ansible.hub.auth_ui
  - silexdata.aap.ah_task_wait
notes:
  - Supports check mode and diff mode.
  - Supports Private Automation Hub 4.11 (AAP 2.6) and later, reached directly or through the AAP gateway. Behind the
    gateway, O(ah_token) may be a gateway OAuth2 token.
  - Lowering the limit only releases references. Run M(silexdata.aap.ah_orphan_cleanup) afterwards to delete the
    content that no remaining version uses and free its storage.
seealso:
  - module: silexdata.aap.ah_ee_image_prune
  - module: silexdata.aap.ah_orphan_cleanup
"""

EXAMPLES = r"""
---
- name: Keep the latest version and two older ones of every container repository
  silexdata.aap.ah_ee_repository_retention:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
    retain_repo_versions: 2

- name: Keep every version of two repositories again
  silexdata.aap.ah_ee_repository_retention:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
    name:
      - ee-minimal-rhel9
      - my-namespace/my-ee
    retain_repo_versions: 0
"""

RETURN = r"""
---
repositories:
  description: Every repository the module checked, changed or not.
  returned: always
  type: list
  elements: dict
  contains:
    name:
      description: Repository name.
      type: str
      sample: ee-minimal-rhel9
    repository_type:
      description: V(container-push) for a repository images are pushed to, V(container) for one synced from a remote.
      type: str
      sample: container-push
    pulp_href:
      description: The repository's pulp API href.
      type: str
      sample: /api/galaxy/pulp/api/v3/repositories/container/container-push/0191f0a6-7d3c-7b4e-9a51-2d6c1f0e5b7a/
    retain_repo_versions_before:
      description: The setting before the module ran. V(0) means every version was kept.
      type: int
      sample: 0
    retain_repo_versions:
      description: The setting after the module ran. V(0) means every version is kept.
      type: int
      sample: 2
    changed:
      description: Whether the setting of this repository was changed, or would be in check mode.
      type: bool
      sample: true
tasks:
  description: The pulp tasks started to apply the changes. Empty when nothing changed and in check mode.
  returned: always
  type: list
  elements: str
  sample:
    - /api/galaxy/pulp/api/v3/tasks/0191f0a7-1b2c-7d3e-8f40-5a6b7c8d9e0f/
"""

from ansible_collections.silexdata.aap.plugins.module_utils.ah_pulp import AHPulpModule


def main():
    argument_spec = dict(
        name=dict(type="list", elements="str"),
        retain_repo_versions=dict(type="int", required=True),
    )
    module = AHPulpModule(argument_spec=argument_spec, supports_check_mode=True)

    retain = module.params["retain_repo_versions"]
    if retain < 0:
        module.fail_json(msg="retain_repo_versions must be 0 (keep every version) or greater.")
    # Pulp stores "keep every version" as null and rejects 0.
    target = retain or None

    repositories = module.container_repositories(names=module.params["name"])

    results = []
    tasks = []
    diff = dict(before={}, after={})
    for repository in repositories:
        current = repository.get("retain_repo_versions")
        changed = current != target
        # Report in the option's terms, where 0 means every version is kept.
        before = current or 0
        results.append(
            dict(
                name=repository["name"],
                repository_type=repository["repository_type"],
                pulp_href=repository["pulp_href"],
                retain_repo_versions_before=before,
                retain_repo_versions=retain,
                changed=changed,
            )
        )
        if not changed:
            continue
        diff["before"][repository["name"]] = before
        diff["after"][repository["name"]] = retain
        if not module.check_mode:
            task = module.dispatch("PATCH", repository["pulp_href"], data={"retain_repo_versions": target})
            if task:
                tasks.append(task)

    if tasks and module.params["wait"]:
        module.wait_for_tasks(tasks)

    result = dict(
        changed=any(item["changed"] for item in results),
        repositories=results,
        tasks=tasks,
    )
    if module._diff:
        result["diff"] = diff
    module.exit_json(**result)


if __name__ == "__main__":
    main()
