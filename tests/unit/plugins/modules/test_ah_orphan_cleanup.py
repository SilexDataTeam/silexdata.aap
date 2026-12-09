# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest
from ansible_collections.silexdata.aap.plugins.modules import ah_orphan_cleanup as module
from ansible_collections.silexdata.aap.tests.unit.plugins.conftest import PULP, Tasks, reply, task_href

CLEANUP = PULP + "orphans/cleanup/"


def reports(content, artifacts):
    return [
        {"message": "Clean up orphan Content", "code": "clean-up.content", "state": "completed", "total": content, "done": content},
        {"message": "Clean up orphan Artifacts", "code": "clean-up.artifacts", "state": "completed", "total": artifacts, "done": artifacts},
    ]


def cleanup_hub(hub, content=0, artifacts=0):
    hub.standalone()
    hub.on("POST", CLEANUP, Tasks(hub, progress_reports=reports(content, artifacts)).dispatch)
    return hub


def test_omitted_options_are_left_to_the_server(hub, run_module):
    cleanup_hub(hub, 3, 7)
    failed, result = run_module(module, {})
    assert not failed, result
    assert hub.sent("POST", CLEANUP)[0].data == {}
    assert result["changed"] is True
    assert result["removed"] == {"content": 3, "artifacts": 7}
    assert result["state"] == "completed"
    assert result["task"] == task_href(1)
    assert len(result["progress_reports"]) == 2


def test_options_are_sent(hub, run_module):
    cleanup_hub(hub)
    failed, result = run_module(module, {"orphan_protection_time": 0, "content_hrefs": [PULP + "content/container/blobs/1/"]})
    assert not failed, result
    assert hub.sent("POST", CLEANUP)[0].data == {"orphan_protection_time": 0, "content_hrefs": [PULP + "content/container/blobs/1/"]}


def test_nothing_deleted_is_no_change(hub, run_module):
    cleanup_hub(hub)
    failed, result = run_module(module, {"orphan_protection_time": 0})
    assert not failed, result
    assert result["changed"] is False
    assert result["removed"] == {"content": 0, "artifacts": 0}


def test_no_wait(hub, run_module):
    cleanup_hub(hub)
    failed, result = run_module(module, {"wait": False})
    assert not failed, result
    assert result == {"changed": True, "task": task_href(1)}
    assert not hub.sent("GET", task_href(1))


def test_check_mode_starts_nothing(hub, run_module):
    cleanup_hub(hub)
    failed, result = run_module(module, {}, check_mode=True)
    assert not failed, result
    assert result == {"changed": True}
    assert not hub.sent("POST", CLEANUP)


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"orphan_protection_time": -1}, "orphan_protection_time must be 0 or greater."),
        ({"content_hrefs": []}, "content_hrefs must not be empty; omit it to delete every orphan."),
    ],
)
def test_invalid_values(hub, run_module, args, message):
    cleanup_hub(hub)
    failed, result = run_module(module, args)
    assert failed
    assert result["msg"] == message
    assert not hub.sent("POST", CLEANUP)


def test_non_superuser(hub, run_module):
    hub.standalone()
    hub.on("POST", CLEANUP, reply(403, {"detail": "You do not have permission to perform this action."}))
    failed, result = run_module(module, {})
    assert failed
    assert result["msg"] == f"Orphan cleanup requires a Private Automation Hub superuser (POST {CLEANUP} returned HTTP 403)."
