#!/usr/bin/python

# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: ah_ee_image_prune
short_description: Remove untagged images from Private Automation Hub execution environment repositories
version_added: 1.0.0
author:
  - Caleb Denney (@cdenney-silex)
description:
  - Removes the untagged images from Private Automation Hub's pushed container (execution environment) repositories.
  - An image is untagged when no tag points to it and no tagged manifest list (multi-architecture image) contains it.
    Promoting images by moving tags leaves the previous builds untagged.
  - Only repositories images are pushed to are pruned. A repository synced from a remote registry mirrors that
    registry's tags.
  - Removing a manifest list also removes the images it lists that nothing else uses, so those are not removed
    separately. Layers that a remaining image still uses are kept.
  - Removed images keep their storage while older repository versions still contain them. Limit the versions kept with
    M(silexdata.aap.ah_ee_repository_retention), then run M(silexdata.aap.ah_orphan_cleanup) to free the storage.
options:
  name:
    description:
      - Names of the pushed container repositories to prune, as Private Automation Hub lists them, for example
        V(my-namespace/my-ee).
      - Every repository named must exist, and must be a pushed repository.
      - When omitted, every pushed container repository is pruned. An empty list prunes none.
    type: list
    elements: str
extends_documentation_fragment:
  - ansible.hub.auth_ui
  - silexdata.aap.ah_task_wait
notes:
  - Supports check mode, which reports the images that would be removed.
  - Supports Private Automation Hub 4.11 (AAP 2.6) and later, reached directly or through the AAP gateway. Behind the
    gateway, O(ah_token) may be a gateway OAuth2 token.
seealso:
  - name: ansible.hub.ah_ee_image
    description: Manages execution environment images by name and tag, in the ansible.hub collection.
    link: https://galaxy.ansible.com/ui/repo/published/ansible/hub/
  - module: silexdata.aap.ah_ee_repository_retention
  - module: silexdata.aap.ah_orphan_cleanup
"""

EXAMPLES = r"""
---
- name: Remove the untagged images from every pushed repository
  silexdata.aap.ah_ee_image_prune:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
  register: pruned

- name: Show what was removed
  ansible.builtin.debug:
    var: pruned.images

- name: List the untagged images of one repository without removing them
  silexdata.aap.ah_ee_image_prune:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
    name:
      - my-namespace/my-ee
  check_mode: true
"""

RETURN = r"""
---
images:
  description:
    - The digests of the untagged images removed, or that would be removed in check mode, by repository name.
    - Repositories with no untagged image are left out.
  returned: always
  type: dict
  sample:
    my-namespace/my-ee:
      - sha256:3f1c8e2a9b7d4c6e5f0a1b2c3d4e5f60718293a4b5c6d7e8f9012a3b4c5d6e7f
tasks:
  description: The pulp tasks started to remove the images. Empty when nothing was removed and in check mode.
  returned: always
  type: list
  elements: str
  sample:
    - /api/galaxy/pulp/api/v3/tasks/0191f0a7-1b2c-7d3e-8f40-5a6b7c8d9e0f/
"""

from ansible_collections.silexdata.aap.plugins.module_utils.ah_pulp import (
    PUSH_REPOSITORY,
    AHPulpModule,
)


def _listed_closure(roots, listed_by_href):
    """Return the manifests listed by ``roots``, directly or through nested lists."""
    found = set()
    stack = list(roots)
    while stack:
        for child in listed_by_href.get(stack.pop(), ()):
            if child not in found:
                found.add(child)
                stack.append(child)
    return found


def untagged_digests(manifests, tagged_hrefs):
    """Return the digests of the untagged images to remove, sorted.

    :param manifests: The repository version's manifests, each with
                      ``pulp_href``, ``digest`` and ``listed_manifests``.
    :param tagged_hrefs: The hrefs of the manifests a tag points to.
    """
    listed_by_href = dict((m["pulp_href"], m.get("listed_manifests") or []) for m in manifests)
    tagged = set(tagged_hrefs)
    in_use = tagged | _listed_closure(tagged, listed_by_href)
    untagged = [m for m in manifests if m["pulp_href"] not in in_use]
    # Removing an untagged manifest list removes the images it lists.
    removed_with_a_list = _listed_closure([m["pulp_href"] for m in untagged], listed_by_href)
    return sorted(m["digest"] for m in untagged if m["pulp_href"] not in removed_with_a_list)


def main():
    argument_spec = dict(
        name=dict(type="list", elements="str"),
    )
    module = AHPulpModule(argument_spec=argument_spec, supports_check_mode=True)

    names = module.params["name"]
    if names is None:
        repositories = module.container_repositories(types=(PUSH_REPOSITORY,))
    else:
        repositories = module.container_repositories(names=names)
        synced = [r["name"] for r in repositories if r["repository_type"] != PUSH_REPOSITORY]
        if synced:
            module.fail_json(
                msg="Only pushed repositories can be pruned; these are synced from a remote registry: {}.".format(", ".join(synced)),
            )

    images = {}
    removals = []
    for repository in repositories:
        version = repository.get("latest_version_href")
        if not version:
            continue
        manifests = module.get_all(
            module.build_pulp_url(
                "content/container/manifests",
                query_params={"repository_version": version, "fields": "pulp_href,digest,listed_manifests"},
            )
        )
        tags = module.get_all(
            module.build_pulp_url(
                "content/container/tags",
                query_params={"repository_version": version, "fields": "tagged_manifest"},
            )
        )
        digests = untagged_digests(manifests, [tag["tagged_manifest"] for tag in tags])
        if digests:
            images[repository["name"]] = digests
            removals.extend((repository["pulp_href"], digest) for digest in digests)

    tasks = []
    if not module.check_mode:
        for repository_href, digest in removals:
            task = module.dispatch("POST", repository_href.rstrip("/") + "/remove_image/", data={"digest": digest})
            if task:
                tasks.append(task)
        if tasks and module.params["wait"]:
            module.wait_for_tasks(tasks)

    module.exit_json(changed=bool(removals), images=images, tasks=tasks)


if __name__ == "__main__":
    main()
