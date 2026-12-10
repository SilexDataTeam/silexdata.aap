# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

from ansible.module_utils import basic
from ansible_collections.silexdata.aap.plugins.modules import ah_repair as module
from ansible_collections.silexdata.aap.tests.unit.plugins.conftest import PULP, Tasks, reply, task_href

REPAIR = PULP + "repair/"


def reports(missing, corrupted, repaired):
    return [
        {"message": "Identify missing units", "code": "repair.missing", "done": missing},
        {"message": "Identify corrupted units", "code": "repair.corrupted", "done": corrupted},
        {"message": "Repair corrupted units", "code": "repair.repaired", "done": repaired},
    ]


def repair_hub(hub, missing=0, corrupted=0, repaired=0):
    hub.standalone()
    hub.on("POST", REPAIR, Tasks(hub, progress_reports=reports(missing, corrupted, repaired)).dispatch)
    return hub


def warnings(monkeypatch):
    seen = []
    monkeypatch.setattr(basic.AnsibleModule, "warn", lambda self, warning: seen.append(warning))
    return seen


def test_verifies_checksums_by_default(hub, run_module, monkeypatch):
    seen = warnings(monkeypatch)
    repair_hub(hub)
    failed, result = run_module(module, {})
    assert not failed, result
    assert hub.sent("POST", REPAIR)[0].data == {"verify_checksums": True}
    assert result["changed"] is False
    assert result["repaired"] == {"missing": 0, "corrupted": 0, "repaired": 0}
    assert result["task"] == task_href(1)
    assert seen == []


def test_repairs_are_a_change(hub, run_module, monkeypatch):
    seen = warnings(monkeypatch)
    repair_hub(hub, missing=1, corrupted=1, repaired=2)
    failed, result = run_module(module, {"verify_checksums": False})
    assert not failed, result
    assert hub.sent("POST", REPAIR)[0].data == {"verify_checksums": False}
    assert result["changed"] is True
    assert seen == []


def test_unrepairable_files_are_warned_about(hub, run_module, monkeypatch):
    seen = warnings(monkeypatch)
    repair_hub(hub, missing=2, corrupted=1, repaired=1)
    failed, result = run_module(module, {})
    assert not failed, result
    assert result["changed"] is True
    assert seen == ["2 damaged stored file(s) could not be repaired: their content has no remote to download it from again."]


def test_check_mode_starts_nothing(hub, run_module):
    repair_hub(hub)
    failed, result = run_module(module, {}, check_mode=True)
    assert not failed, result
    assert result == {"changed": True}
    assert not hub.sent("POST", REPAIR)


def test_no_wait(hub, run_module):
    repair_hub(hub)
    failed, result = run_module(module, {"wait": False})
    assert not failed, result
    assert result == {"changed": True, "task": task_href(1)}


def test_non_superuser(hub, run_module):
    hub.standalone()
    hub.on("POST", REPAIR, reply(403, {"detail": "You do not have permission to perform this action."}))
    failed, result = run_module(module, {})
    assert failed
    assert result["msg"] == f"Repair requires a Private Automation Hub superuser (POST {REPAIR} returned HTTP 403)."
