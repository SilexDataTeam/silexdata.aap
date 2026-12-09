#!/usr/bin/python

# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: ah_orphan_cleanup
short_description: Delete orphaned content from Private Automation Hub
version_added: 1.0.0
author:
  - Caleb Denney (@cdenney-silex)
description:
  - Runs pulp's orphan cleanup on Private Automation Hub. It deletes the content that no repository version uses any
    more, and the stored files (artifacts) that no content uses, freeing their storage.
  - The cleanup covers the whole hub, collections as well as execution environment images.
  - Content becomes orphaned when it is removed from a repository and every repository version that contained it has
    been deleted, for example after M(silexdata.aap.ah_ee_image_prune) and
    M(silexdata.aap.ah_ee_repository_retention).
options:
  orphan_protection_time:
    description:
      - Minutes that content must have been orphaned before it is deleted. This protects content that a running
        upload or sync is about to use.
      - V(0) deletes every orphan now.
      - When omitted, the hub's C(ORPHAN_PROTECTION_TIME) setting applies, 1440 minutes (one day) by default.
    type: int
  content_hrefs:
    description:
      - Delete only these orphaned content units, given by their pulp API href. Content in use is never deleted.
      - When omitted, every orphan is deleted.
    type: list
    elements: str
extends_documentation_fragment:
  - ansible.hub.auth_ui
  - silexdata.aap.ah_task_wait
notes:
  - Requires a Private Automation Hub superuser. Behind the AAP gateway, a gateway superuser is one.
  - Supports check mode, in which nothing is started and the module reports a change.
  - When O(wait=true), the module reports a change only when the cleanup deleted something.
  - Supports Private Automation Hub 4.11 (AAP 2.6) and later, reached directly or through the AAP gateway. Behind the
    gateway, O(ah_token) may be a gateway OAuth2 token.
seealso:
  - module: silexdata.aap.ah_ee_image_prune
  - module: silexdata.aap.ah_ee_repository_retention
"""

EXAMPLES = r"""
---
- name: Delete every orphan now
  silexdata.aap.ah_orphan_cleanup:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
    orphan_protection_time: 0
  register: cleanup

- name: Show how much was deleted
  ansible.builtin.debug:
    var: cleanup.removed

- name: Start a cleanup with the hub's default protection time and do not wait for it
  silexdata.aap.ah_orphan_cleanup:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
    wait: false
"""

RETURN = r"""
---
task:
  description: The pulp task of the cleanup.
  returned: when the cleanup was started
  type: str
  sample: /api/galaxy/pulp/api/v3/tasks/0191f0a7-1b2c-7d3e-8f40-5a6b7c8d9e0f/
state:
  description: The task's final state.
  returned: when O(wait=true) and the cleanup was started
  type: str
  sample: completed
removed:
  description: How much the cleanup deleted.
  returned: when O(wait=true) and the cleanup was started
  type: dict
  contains:
    content:
      description: Number of content units deleted.
      type: int
      sample: 12
    artifacts:
      description: Number of stored files deleted.
      type: int
      sample: 30
progress_reports:
  description: The task's progress reports, as pulp returned them.
  returned: when O(wait=true) and the cleanup was started
  type: list
  elements: dict
"""

from ansible_collections.silexdata.aap.plugins.module_utils.ah_pulp import (
    AHPulpModule,
    progress_totals,
)

PERMISSION_HINT = "Orphan cleanup requires a Private Automation Hub superuser"


def main():
    argument_spec = dict(
        orphan_protection_time=dict(type="int"),
        content_hrefs=dict(type="list", elements="str"),
    )
    module = AHPulpModule(argument_spec=argument_spec, supports_check_mode=True)

    body = {}
    protection_time = module.params["orphan_protection_time"]
    if protection_time is not None:
        if protection_time < 0:
            module.fail_json(msg="orphan_protection_time must be 0 or greater.")
        body["orphan_protection_time"] = protection_time
    content_hrefs = module.params["content_hrefs"]
    if content_hrefs is not None:
        if not content_hrefs:
            module.fail_json(msg="content_hrefs must not be empty; omit it to delete every orphan.")
        body["content_hrefs"] = content_hrefs

    if module.check_mode:
        module.exit_json(changed=True)

    task_href = module.dispatch("POST", module.build_pulp_url("orphans/cleanup"), data=body, permission_hint=PERMISSION_HINT)
    if not module.params["wait"]:
        module.exit_json(changed=True, task=task_href)

    task = module.wait_for_tasks([task_href])[0]
    totals = progress_totals(task)
    removed = dict(
        content=totals.get("clean-up.content", 0),
        artifacts=totals.get("clean-up.artifacts", 0),
    )
    module.exit_json(
        changed=any(removed.values()),
        task=task_href,
        state=task.get("state"),
        removed=removed,
        progress_reports=task.get("progress_reports") or [],
    )


if __name__ == "__main__":
    main()
