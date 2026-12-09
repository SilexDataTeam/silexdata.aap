# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type


class ModuleDocFragment:
    # Options of the modules that start Private Automation Hub (pulp) tasks.
    # Names and defaults match ansible.hub's ah_ee_repository_sync.
    DOCUMENTATION = r"""
---
options:
  wait:
    description:
      - Wait for the pulp tasks the module starts to finish before returning.
      - The module polls each task with short requests, so a long task does not hold a request open past a proxy
        timeout, such as the AAP gateway's.
      - When V(false), the module returns the task URLs as soon as the tasks are started.
    type: bool
    default: true
  interval:
    description:
      - Seconds between two polls of a task's state.
    type: float
    default: 1
  timeout:
    description:
      - When waiting, fail after this many seconds if a task has not finished. The task itself keeps running.
      - By default, wait for as long as the tasks take.
    type: int
"""
