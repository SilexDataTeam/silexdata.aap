# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

"""A fake Private Automation Hub behind ansible.hub's HTTP layer, and a module runner.

The fake replaces ``ansible.module_utils.urls.Request`` inside ansible.hub's
``ah_api_module``, so ansible.hub's own connection code - gateway detection,
CSRF cookie, server version - runs for real against it.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlsplit

import pytest
from ansible.module_utils import basic
from ansible.module_utils.common.text.converters import to_bytes
from ansible_collections.ansible.hub.plugins.module_utils import ah_api_module

HOST = "hub.example.com"
PULP = "/api/galaxy/pulp/api/v3/"
TOKEN = "s3cr3t-token"


class ModuleExit(Exception):
    """exit_json or fail_json was called; args[0] is (failed, result)."""


class Response:
    """Enough of http.client.HTTPResponse for ansible.hub."""

    def __init__(self, status, body=None, headers=None):
        self.status = status
        self._body = b"" if body is None else json.dumps(body).encode()
        self._headers = headers or []

    def read(self):
        return self._body

    def getheaders(self):
        return self._headers


def reply(status=200, body=None, headers=None):
    """A route handler answering every request the same way."""
    return lambda request: (status, body, headers)


def page(items, total=None):
    """A pulp listing page."""
    return {"count": len(items) if total is None else total, "next": None, "previous": None, "results": items}


class Request:
    """One request the module sent."""

    def __init__(self, method, url, headers, data):
        parts = urlsplit(url)
        self.method = method
        self.path = parts.path
        self.query = dict(parse_qsl(parts.query))
        self.headers = headers
        self.data = json.loads(data) if data else None


class FakeHub:
    """Answers requests by (method, path) and records them.

    A route handler takes the Request and returns (status, body, headers).
    Statuses of 400 and above are raised as HTTPError, as urllib does.
    """

    def __init__(self):
        self.routes = {}
        self.requests = []
        self.gateway = False

    def on(self, method, path, handler):
        self.routes[(method, path)] = handler
        return self

    def sent(self, method=None, path=None):
        return [r for r in self.requests if (method is None or r.method == method) and (path is None or r.path == path)]

    def standalone(self, version="4.11.3"):
        """Routes of a hub reached directly."""
        self.on("GET", "/api/", reply(404, {"detail": "Not found."}))
        return self._hub(version)

    def behind_gateway(self, version="4.11.3"):
        """Routes of a hub behind the AAP gateway."""
        self.gateway = True
        self.on("GET", "/api/", reply(200, {"description": "REST API", "apis": {"gateway": "/api/gateway/", "galaxy": "/api/galaxy/"}}))
        return self._hub(version)

    def _hub(self, version):
        self.on("GET", "/api/galaxy/", reply(200, {"server_version": version}))
        self.on("GET", "/api/galaxy/_ui/v1/auth/login/", reply(204, None, [("Set-Cookie", "csrftoken=csrf123; Path=/")]))
        self.on("POST", "/api/galaxy/_ui/v1/auth/logout/", reply(204))
        self.on("GET", "/api/galaxy/_ui/v1/me/", reply(200, {"username": "admin", "is_anonymous": False}))
        return self

    def session(self, **kwargs):
        hub = self

        class Session:
            def __init__(self):
                self.headers = dict(kwargs.get("headers") or {})

            def open(self, method, url, headers=None, data=None, timeout=None):
                request = Request(method, url, dict(self.headers, **(headers or {})), data)
                hub.requests.append(request)
                handler = hub.routes.get((method, request.path))
                if handler is None:
                    raise AssertionError(f"unexpected request: {method} {request.path}")
                status, body, response_headers = handler(request)
                if status >= 400:
                    raise HTTPError(url, status, "error", {}, io.BytesIO(json.dumps(body or {}).encode()))
                return Response(status, body, response_headers)

        return Session()


@pytest.fixture
def hub(monkeypatch):
    fake = FakeHub()
    monkeypatch.setattr(ah_api_module, "Request", fake.session)
    monkeypatch.setattr(ah_api_module.socket, "gethostbyname", lambda host: "192.0.2.10")
    monkeypatch.setattr(ah_api_module.time, "sleep", lambda seconds: None)
    return fake


@pytest.fixture
def run_module(monkeypatch):
    """run_module(module, args, check_mode=False, diff=False) -> (failed, result)."""

    def exit_json(self, **kwargs):
        kwargs.setdefault("changed", False)
        raise ModuleExit((False, kwargs))

    def fail_json(self, **kwargs):
        raise ModuleExit((True, kwargs))

    monkeypatch.setattr(basic.AnsibleModule, "exit_json", exit_json)
    monkeypatch.setattr(basic.AnsibleModule, "fail_json", fail_json)
    monkeypatch.setattr(basic.AnsibleModule, "warn", lambda self, warning: self.__dict__.setdefault("_test_warnings", []).append(warning))

    def run(module, args, check_mode=False, diff=False, auth=None):
        module_args = {"ah_host": HOST, "ah_token": TOKEN, "_ansible_check_mode": check_mode, "_ansible_diff": diff}
        if auth is not None:
            module_args.pop("ah_token")
            module_args.update(auth)
        module_args.update(args)
        basic._ANSIBLE_ARGS = to_bytes(json.dumps({"ANSIBLE_MODULE_ARGS": module_args}))
        # ansible-core 2.19+ requires a serialization profile alongside the args.
        basic._ANSIBLE_PROFILE = "legacy"
        try:
            module.main()
        except ModuleExit as exc:
            return exc.args[0]
        raise AssertionError("module exited without exit_json or fail_json")

    return run


def repository(name, repository_type="container-push", retain=None, version=1):
    """A pulp container repository, as listed with the modules' fields."""
    href = "{}repositories/container/{}/{}/".format(PULP, repository_type, name.replace("/", "-"))
    return {
        "name": name,
        "pulp_href": href,
        "pulp_type": f"container.{repository_type}",
        "latest_version_href": f"{href}versions/{version}/" if version else None,
        "retain_repo_versions": retain,
    }


def task_href(n):
    return f"{PULP}tasks/{n:08d}-0000-0000-0000-000000000000/"


class Tasks:
    """Dispatched tasks: each POST/PATCH gets a new task href; GETs report it completed."""

    def __init__(self, hub, progress_reports=None, state="completed"):
        self.hub = hub
        self.count = 0
        self.progress_reports = progress_reports or []
        self.state = state

    def dispatch(self, request):
        self.count += 1
        href = task_href(self.count)
        self.hub.on(
            "GET",
            href,
            reply(
                200,
                {
                    "pulp_href": href,
                    "name": "test",
                    "state": self.state,
                    "progress_reports": self.progress_reports,
                    "error": {"description": "boom"} if self.state == "failed" else None,
                },
            ),
        )
        return 202, {"task": href}, None
