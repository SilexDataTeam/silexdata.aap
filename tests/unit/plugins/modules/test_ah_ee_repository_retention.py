# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest
from ansible_collections.silexdata.aap.plugins.modules import ah_ee_repository_retention as module
from ansible_collections.silexdata.aap.tests.unit.plugins.conftest import PULP, Tasks, page, reply, repository, task_href

PUSH = PULP + "repositories/container/container-push/"
SYNCED = PULP + "repositories/container/container/"


@pytest.fixture
def repos(hub):
    hub.standalone()
    hub.on("GET", PUSH, reply(200, page([repository("pushed", retain=None), repository("ns/kept-two", retain=2)])))
    hub.on("GET", SYNCED, reply(200, page([repository("synced", "container", retain=5)])))
    tasks = Tasks(hub)
    for name, repository_type in (("pushed", "container-push"), ("ns/kept-two", "container-push"), ("synced", "container")):
        hub.on("PATCH", repository(name, repository_type)["pulp_href"], tasks.dispatch)
    return hub


def patched(hub):
    return dict((r.path, r.data) for r in hub.sent("PATCH"))


def test_sets_every_repository_that_differs(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 2})
    assert not failed, result
    assert result["changed"] is True
    assert patched(repos) == {
        repository("pushed")["pulp_href"]: {"retain_repo_versions": 2},
        repository("synced", "container")["pulp_href"]: {"retain_repo_versions": 2},
    }
    assert result["tasks"] == [task_href(1), task_href(2)]
    # Both tasks were waited for.
    assert [r.path for r in repos.sent("GET") if "/tasks/" in r.path] == [task_href(1), task_href(2)]
    assert [(r["name"], r["retain_repo_versions_before"], r["changed"]) for r in result["repositories"]] == [
        ("pushed", 0, True),
        ("ns/kept-two", 2, False),
        ("synced", 5, True),
    ]
    assert all(r["retain_repo_versions"] == 2 for r in result["repositories"])


def test_zero_keeps_every_version_and_is_sent_as_null(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 0, "name": ["ns/kept-two"]})
    assert not failed, result
    assert patched(repos) == {repository("ns/kept-two")["pulp_href"]: {"retain_repo_versions": None}}
    assert result["repositories"][0]["retain_repo_versions"] == 0


def test_unchanged_repositories_are_not_touched(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 2, "name": ["ns/kept-two"]})
    assert not failed, result
    assert result["changed"] is False
    assert not repos.sent("PATCH")
    assert result["tasks"] == []


def test_check_mode_reports_without_changing(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 2}, check_mode=True)
    assert not failed, result
    assert result["changed"] is True
    assert not repos.sent("PATCH")
    assert result["tasks"] == []


def test_diff_mode(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 3, "name": ["ns/kept-two", "pushed"]}, diff=True)
    assert not failed, result
    assert result["diff"] == {"before": {"ns/kept-two": 2, "pushed": 0}, "after": {"ns/kept-two": 3, "pushed": 3}}


def test_empty_name_list_updates_nothing(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 2, "name": []})
    assert not failed, result
    assert result["changed"] is False
    assert result["repositories"] == []


def test_unknown_repository_fails_before_any_change(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 2, "name": ["pushed", "nope"]})
    assert failed
    assert result["msg"] == "Container repositories not found: nope."
    assert not repos.sent("PATCH")


def test_negative_value_fails(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": -1})
    assert failed
    assert result["msg"] == "retain_repo_versions must be 0 (keep every version) or greater."


def test_no_wait_returns_the_tasks_unpolled(repos, run_module):
    failed, result = run_module(module, {"retain_repo_versions": 2, "wait": False})
    assert not failed, result
    assert result["tasks"] == [task_href(1), task_href(2)]
    assert not [r for r in repos.sent("GET") if "/tasks/" in r.path]


def test_synchronous_update_needs_no_wait(hub, run_module):
    # pulpcore 3.105 (AAP 2.7) can answer a PATCH with 200 and the object.
    hub.standalone()
    hub.on("GET", PUSH, reply(200, page([repository("pushed")])))
    hub.on("GET", SYNCED, reply(200, page([])))
    hub.on("PATCH", repository("pushed")["pulp_href"], reply(200, repository("pushed", retain=2)))
    failed, result = run_module(module, {"retain_repo_versions": 2})
    assert not failed, result
    assert result["changed"] is True
    assert result["tasks"] == []


def test_missing_required_option(hub, run_module):
    failed, result = run_module(module, {})
    assert failed
    assert "retain_repo_versions" in result["msg"]
    # Argument validation fails before any request.
    assert not hub.requests
