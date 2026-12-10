# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import itertools

import pytest
from ansible_collections.silexdata.aap.plugins.module_utils import ah_pulp
from ansible_collections.silexdata.aap.plugins.module_utils.ah_pulp import AHPulpModule, progress_totals
from ansible_collections.silexdata.aap.tests.unit.plugins.conftest import PULP, TOKEN, Tasks, page, reply, repository, task_href


class Probe:
    """A module whose main() builds an AHPulpModule and exits with action(module)."""

    def __init__(self, action=None):
        self.action = action or (lambda module: {})

    def main(self):
        module = AHPulpModule(argument_spec={}, supports_check_mode=True)
        module.exit_json(**self.action(module))


def me(hub, accepted):
    """Answer the current-user request as authenticated only for the given Authorization headers."""

    def handler(request):
        if request.headers.get("Authorization") in accepted:
            return 200, {"username": "admin", "is_anonymous": False}, None
        # galaxy_ng answers an unauthenticated request with the anonymous user.
        return 200, {"username": "", "is_anonymous": True}, None

    hub.on("GET", "/api/galaxy/_ui/v1/me/", handler)


# ----------------------------------------------------------------------
# Authentication
# ----------------------------------------------------------------------


def test_direct_hub_keeps_ansible_hubs_token_scheme(hub, run_module):
    hub.standalone()
    failed, result = run_module(Probe(), {})
    assert not failed, result
    version_request = hub.sent("GET", "/api/galaxy/")[0]
    assert version_request.headers["Authorization"] == "Token " + TOKEN


def test_gateway_token_is_sent_as_bearer(hub, run_module):
    hub.behind_gateway()
    me(hub, ["Bearer " + TOKEN])
    failed, result = run_module(Probe(), {})
    assert not failed, result
    assert hub.sent("GET", "/api/galaxy/")[0].headers["Authorization"] == "Bearer " + TOKEN
    # A token header needs no session, so no CSRF login request and no logout.
    assert not hub.sent("GET", "/api/galaxy/_ui/v1/auth/login/")
    assert not hub.sent("POST", "/api/galaxy/_ui/v1/auth/logout/")


def test_hub_token_through_the_gateway_falls_back_to_token(hub, run_module):
    hub.behind_gateway()
    me(hub, ["Token " + TOKEN])
    failed, result = run_module(Probe(), {})
    assert not failed, result
    assert [r.headers["Authorization"] for r in hub.sent("GET", "/api/galaxy/_ui/v1/me/")] == [
        "Bearer " + TOKEN,
        "Token " + TOKEN,
    ]
    assert hub.sent("GET", "/api/galaxy/")[0].headers["Authorization"] == "Token " + TOKEN


@pytest.mark.parametrize("status", [401, 403])
def test_gateway_rejection_status_also_falls_back(hub, run_module, status):
    hub.behind_gateway()
    hub.on(
        "GET",
        "/api/galaxy/_ui/v1/me/",
        lambda r: (200, {"username": "admin"}, None) if r.headers["Authorization"].startswith("Token ") else (status, {}, None),
    )
    failed, result = run_module(Probe(), {})
    assert not failed, result


def test_token_rejected_both_ways_fails_without_leaking_it(hub, run_module):
    hub.behind_gateway()
    me(hub, [])
    failed, result = run_module(Probe(), {})
    assert failed
    assert "rejected" in result["msg"]
    assert TOKEN not in result["msg"]


def test_password_behind_the_gateway_uses_ansible_hubs_basic_auth(hub, run_module):
    hub.behind_gateway()
    failed, result = run_module(Probe(), {}, auth={"ah_username": "admin", "ah_password": "pw"})
    assert not failed, result
    assert hub.sent("GET", "/api/galaxy/")[0].headers["Authorization"].startswith("Basic ")


# ----------------------------------------------------------------------
# Validation of the wait options
# ----------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "message"),
    [
        ({"interval": 0}, "interval must be greater than 0."),
        ({"timeout": 0}, "timeout must be greater than 0."),
    ],
)
def test_wait_options_are_validated(hub, run_module, args, message):
    hub.standalone()
    failed, result = run_module(Probe(), args)
    assert failed
    assert result["msg"] == message


# ----------------------------------------------------------------------
# Listings
# ----------------------------------------------------------------------


def test_get_all_follows_next_on_the_configured_host(hub, run_module):
    hub.standalone()
    path = PULP + "content/container/tags/"

    def tags(request):
        if request.query["offset"] == "0":
            # Behind a proxy pulp may link to a host the client cannot reach.
            return 200, {"count": 3, "next": "http://api:8000" + path + "?limit=2&offset=2", "results": [{"n": 1}, {"n": 2}]}, None
        return 200, {"count": 3, "next": None, "results": [{"n": 3}]}, None

    hub.on("GET", path, tags)
    failed, result = run_module(Probe(lambda m: {"items": m.get_all(m.build_pulp_url("content/container/tags"))}), {})
    assert not failed, result
    assert result["items"] == [{"n": 1}, {"n": 2}, {"n": 3}]
    assert [r.query["offset"] for r in hub.sent("GET", path)] == ["0", "2"]
    assert hub.sent("GET", path)[0].query["limit"] == "100"


def test_get_all_reads_galaxy_style_pages(hub, run_module):
    hub.standalone()
    path = "/api/galaxy/v3/plugin/execution-environments/repositories/"

    def handler(request):
        if request.query["offset"] == "0":
            return 200, {"meta": {"count": 2}, "links": {"next": path + "?limit=1&offset=1"}, "data": [{"n": 1}]}, None
        return 200, {"meta": {"count": 2}, "links": {"next": None}, "data": [{"n": 2}]}, None

    hub.on("GET", path, handler)
    failed, result = run_module(Probe(lambda m: {"items": m.get_all(m.build_plugin_url("execution-environments/repositories"))}), {})
    assert not failed, result
    assert result["items"] == [{"n": 1}, {"n": 2}]


def test_get_all_fails_when_pagination_does_not_advance(hub, run_module):
    hub.standalone()
    path = PULP + "content/container/tags/"
    hub.on("GET", path, reply(200, {"count": 9, "next": path + "?limit=100&offset=0", "results": []}))
    failed, result = run_module(Probe(lambda m: {"items": m.get_all(m.build_pulp_url("content/container/tags"))}), {})
    assert failed
    assert "did not advance" in result["msg"]


def test_container_repositories_lists_push_and_synced(hub, run_module):
    hub.standalone()
    hub.on("GET", PULP + "repositories/container/container-push/", reply(200, page([repository("a")])))
    hub.on("GET", PULP + "repositories/container/container/", reply(200, page([repository("b", "container")])))
    failed, result = run_module(Probe(lambda m: {"repos": m.container_repositories()}), {})
    assert not failed, result
    assert [(r["name"], r["repository_type"]) for r in result["repos"]] == [("a", "container-push"), ("b", "container")]
    assert hub.sent("GET", PULP + "repositories/container/container-push/")[0].query["fields"] == ah_pulp.REPOSITORY_FIELDS


def test_container_repositories_fails_on_missing_names(hub, run_module):
    hub.standalone()
    hub.on("GET", PULP + "repositories/container/container-push/", reply(200, page([repository("a")])))
    hub.on("GET", PULP + "repositories/container/container/", reply(200, page([])))
    failed, result = run_module(Probe(lambda m: {"repos": m.container_repositories(names=["a", "nope"])}), {})
    assert failed
    assert result["missing"] == ["nope"]


# ----------------------------------------------------------------------
# Tasks
# ----------------------------------------------------------------------


def test_dispatch_returns_none_for_a_synchronous_answer(hub, run_module):
    hub.standalone()
    href = repository("a")["pulp_href"]
    hub.on("PATCH", href, reply(200, repository("a")))
    failed, result = run_module(Probe(lambda m: {"task": m.dispatch("PATCH", href, data={})}), {})
    assert not failed, result
    assert result["task"] is None


def test_dispatch_names_the_required_permission_on_403(hub, run_module):
    hub.standalone()
    hub.on("POST", PULP + "repair/", reply(403, {"detail": "You do not have permission to perform this action."}))
    failed, result = run_module(Probe(lambda m: {"task": m.dispatch("POST", m.build_pulp_url("repair"), data={}, permission_hint="Needs a superuser")}), {})
    assert failed
    assert result["msg"].startswith(f"Needs a superuser (POST {PULP}repair/ returned HTTP 403)")


def test_request_errors_name_the_request_and_pulps_reason(hub, run_module):
    hub.standalone()
    href = repository("a")["pulp_href"]
    hub.on("PATCH", href, reply(400, {"retain_repo_versions": ["Ensure this value is greater than or equal to 1."]}))
    failed, result = run_module(Probe(lambda m: {"task": m.dispatch("PATCH", href, data={"retain_repo_versions": 0})}), {})
    assert failed
    assert result["msg"].startswith(f"PATCH {href} returned HTTP 400: ")
    assert "greater than or equal to 1" in result["msg"]
    assert result["status"] == 400


def test_request_errors_do_not_echo_the_token(hub, run_module):
    hub.standalone()
    hub.on("POST", PULP + "repair/", reply(400, {"detail": "bad token " + TOKEN}))
    failed, result = run_module(Probe(lambda m: {"task": m.dispatch("POST", m.build_pulp_url("repair"), data={})}), {})
    assert failed
    assert TOKEN not in result["msg"]


def test_wait_for_tasks_fails_on_a_failed_task(hub, run_module):
    hub.standalone()
    tasks = Tasks(hub, state="failed")
    hub.on("POST", PULP + "repair/", tasks.dispatch)
    failed, result = run_module(Probe(lambda m: {"tasks": m.wait_for_tasks([m.dispatch("POST", m.build_pulp_url("repair"))])}), {})
    assert failed
    assert result["msg"] == "Pulp task test failed: boom"


def test_wait_for_tasks_times_out(hub, run_module, monkeypatch):
    hub.standalone()
    hub.on("GET", task_href(1), reply(200, {"state": "running"}))
    clock = itertools.count(0, 5)
    monkeypatch.setattr(ah_pulp.time, "time", lambda: next(clock))
    failed, result = run_module(Probe(lambda m: {"tasks": m.wait_for_tasks([task_href(1)])}), {"timeout": 12})
    assert failed
    assert result["msg"] == "Timed out after 12 seconds waiting for 1 pulp task(s)."
    assert result["tasks"] == [task_href(1)]


def test_wait_for_tasks_polls_until_completed(hub, run_module):
    hub.standalone()
    states = iter(["waiting", "running", "completed"])
    hub.on("GET", task_href(1), lambda r: (200, {"state": next(states)}, None))
    failed, result = run_module(Probe(lambda m: {"tasks": m.wait_for_tasks([task_href(1)])}), {})
    assert not failed, result
    assert result["tasks"] == [{"state": "completed"}]
    assert len(hub.sent("GET", task_href(1))) == 3


def test_progress_totals_sums_by_code():
    task = {
        "progress_reports": [
            {"code": "clean-up.content", "done": 3},
            {"code": "clean-up.artifacts", "done": 5},
            {"message": "no code", "done": None},
        ]
    }
    assert progress_totals(task) == {"clean-up.content": 3, "clean-up.artifacts": 5, "no code": 0}
