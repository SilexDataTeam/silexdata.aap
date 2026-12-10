#!/usr/bin/python

# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: ah_repair
short_description: Verify and repair the stored files of Private Automation Hub
version_added: 1.0.0
author:
  - Caleb Denney (@cdenney-silex)
description:
  - Runs pulp's repair of every stored file (artifact) in Private Automation Hub. Each file is checked for being
    missing and, optionally, for a checksum mismatch.
  - A damaged file is downloaded again when its content came from a remote, such as a synced repository. Content that
    was uploaded or pushed has no remote to download it from, so it is reported but cannot be repaired.
options:
  verify_checksums:
    description:
      - Also compute every file's checksum and compare it with the recorded one. This reads every stored file.
      - When V(false), only missing files are detected.
    type: bool
    default: true
extends_documentation_fragment:
  - ansible.hub.auth_ui
  - silexdata.aap.ah_task_wait
notes:
  - Requires a Private Automation Hub superuser. Behind the AAP gateway, a gateway superuser is one.
  - Supports check mode, in which nothing is started and the module reports a change.
  - When O(wait=true), the module reports a change only when a file was repaired, and warns about damaged files it could
    not repair.
  - A full repair with O(verify_checksums=true) can take hours on a large hub. Set O(timeout), or O(wait=false) and
    follow the task in the hub.
  - Supports Private Automation Hub 4.11 (AAP 2.6) and later, reached directly or through the AAP gateway. Behind the
    gateway, O(ah_token) may be a gateway OAuth2 token.
"""

EXAMPLES = r"""
---
- name: Verify and repair every stored file
  silexdata.aap.ah_repair:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
  register: repair

- name: Show what the repair found
  ansible.builtin.debug:
    var: repair.repaired

- name: Only look for missing files, and do not wait
  silexdata.aap.ah_repair:
    ah_host: hub.example.com
    ah_token: "{{ hub_token }}"
    verify_checksums: false
    wait: false
"""

RETURN = r"""
---
task:
  description: The pulp task of the repair.
  returned: when the repair was started
  type: str
  sample: /api/galaxy/pulp/api/v3/tasks/0191f0a7-1b2c-7d3e-8f40-5a6b7c8d9e0f/
state:
  description: The task's final state.
  returned: when O(wait=true) and the repair was started
  type: str
  sample: completed
repaired:
  description: What the repair found and fixed.
  returned: when O(wait=true) and the repair was started
  type: dict
  contains:
    missing:
      description: Number of stored files found missing.
      type: int
      sample: 0
    corrupted:
      description: Number of stored files whose checksum did not match.
      type: int
      sample: 1
    repaired:
      description: Number of missing or corrupted files downloaded again.
      type: int
      sample: 1
progress_reports:
  description: The task's progress reports, as pulp returned them.
  returned: when O(wait=true) and the repair was started
  type: list
  elements: dict
"""

from ansible_collections.silexdata.aap.plugins.module_utils.ah_pulp import (
    AHPulpModule,
    progress_totals,
)

PERMISSION_HINT = "Repair requires a Private Automation Hub superuser"


def main():
    argument_spec = dict(
        verify_checksums=dict(type="bool", default=True),
    )
    module = AHPulpModule(argument_spec=argument_spec, supports_check_mode=True)

    if module.check_mode:
        module.exit_json(changed=True)

    task_href = module.dispatch(
        "POST",
        module.build_pulp_url("repair"),
        data={"verify_checksums": module.params["verify_checksums"]},
        permission_hint=PERMISSION_HINT,
    )
    if not module.params["wait"]:
        module.exit_json(changed=True, task=task_href)

    task = module.wait_for_tasks([task_href])[0]
    totals = progress_totals(task)
    repaired = dict(
        missing=totals.get("repair.missing", 0),
        corrupted=totals.get("repair.corrupted", 0),
        repaired=totals.get("repair.repaired", 0),
    )
    unrepaired = repaired["missing"] + repaired["corrupted"] - repaired["repaired"]
    if unrepaired > 0:
        module.warn(f"{unrepaired} damaged stored file(s) could not be repaired: their content has no remote to download it from again.")
    module.exit_json(
        changed=repaired["repaired"] > 0,
        task=task_href,
        state=task.get("state"),
        repaired=repaired,
        progress_reports=task.get("progress_reports") or [],
    )


if __name__ == "__main__":
    main()
