# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

"""Pulp API helpers shared by the silexdata.aap Private Automation Hub modules.

``AHPulpModule`` extends ``AHAPIModule`` from the ansible.hub collection, so the
modules take exactly the same connection options as ansible.hub's. Because
ansible.hub's module_utils are GPL-3.0-or-later, so is this file, rather than
the BSD-2-Clause usual for module_utils.

It adds only what ansible.hub lacks:

- a gateway token sent as ``Bearer`` when the hub sits behind the AAP gateway,
- pagination that never truncates,
- dispatching pulp tasks and waiting for them with short polling requests, so
  no single HTTP request stays open long enough to hit a proxy timeout.
"""

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import json
import time
from urllib.error import HTTPError
from urllib.parse import parse_qsl, urlencode, urlparse

from ansible.module_utils.common.parameters import remove_values
from ansible_collections.ansible.hub.plugins.module_utils.ah_api_module import AHAPIModule

PAGE_SIZE = 100

TASK_FAILED_STATES = ("failed", "canceled")
TASK_FINISHED_STATES = ("completed", "skipped") + TASK_FAILED_STATES

PUSH_REPOSITORY = "container-push"
SYNCED_REPOSITORY = "container"
REPOSITORY_FIELDS = "name,pulp_href,pulp_type,latest_version_href,retain_repo_versions"


class AHPulpModule(AHAPIModule):
    """An ``AHAPIModule`` that also drives pulp tasks.

    The ``wait``, ``interval`` and ``timeout`` options are added to every
    module's argument spec, with the names and defaults ansible.hub uses.
    """

    TASK_WAIT_ARGSPEC = dict(
        wait=dict(type="bool", default=True),
        interval=dict(type="float", default=1.0),
        timeout=dict(type="int"),
    )

    def __init__(self, argument_spec, **kwargs):
        full_argspec = dict(self.TASK_WAIT_ARGSPEC)
        full_argspec.update(argument_spec)
        self.token_scheme = None
        super().__init__(argument_spec=full_argspec, **kwargs)
        if self.params["interval"] <= 0:
            self.fail_json(msg="interval must be greater than 0.")
        if self.params["timeout"] is not None and self.params["timeout"] <= 0:
            self.fail_json(msg="timeout must be greater than 0.")

    # ------------------------------------------------------------------
    # Authentication
    # ------------------------------------------------------------------

    def authenticate(self):
        """Authenticate, sending a token as ``Bearer`` behind the AAP gateway.

        ansible.hub always sends a token as ``Authorization: Token``. Behind the
        AAP gateway, the gateway only recognises its own OAuth2 tokens as
        ``Bearer`` (older gateways reject them as ``Token``), and forwards a
        request it cannot authenticate to the hub unchanged. So behind the
        gateway, try ``Bearer`` first, which covers a gateway token, then
        ``Token``, which covers a hub-local token. A hub reached directly, and
        username/password authentication, keep ansible.hub's behaviour.
        """
        if not (self.oauth_token and self.behind_resource_server):
            return super().authenticate()

        url = self.build_ui_url("me")
        for scheme in ("Bearer", "Token"):
            self.session.headers["Authorization"] = f"{scheme} {self.oauth_token}"
            if self._token_accepted(url):
                self.token_scheme = scheme
                self.authenticated = True
                return None
        self.session.headers.pop("Authorization", None)
        self.fail_json(msg=f"The token was rejected by {self.host} as both a gateway token (Bearer) and a hub token (Token).")
        return None

    def _token_accepted(self, url):
        """Return whether an authenticated GET of the current user succeeds."""
        try:
            response = self.session.open("GET", url.geturl(), timeout=self.request_timeout)
        except HTTPError as e:
            if e.code in (401, 403):
                return False
            self.fail_json(msg=f"Unexpected HTTP {e.code} while authenticating against {display_path(url)}.")
        except Exception as e:
            self.fail_json(msg=f"Unable to authenticate against {self.host}: {e}")
        try:
            body = json.loads(response.read() or b"{}")
        except ValueError:
            return False
        # The hub answers an unauthenticated request for the current user with
        # an anonymous user rather than an error.
        return not body.get("is_anonymous", False) and bool(body.get("username"))

    def logout(self):
        """Skip ansible.hub's session logout when authenticated with a token header."""
        if self.token_scheme:
            self.authenticated = False
            return
        super().logout()

    # ------------------------------------------------------------------
    # Requests
    # ------------------------------------------------------------------

    def href_url(self, href, query=None):
        """Return a URL on the configured host for a pulp href or ``next`` link.

        Only the path and query of ``href`` are used: behind a proxy, pulp may
        build absolute links from a hostname the client cannot reach.
        """
        parsed = urlparse(href)
        params = dict(parse_qsl(parsed.query))
        if query:
            params.update(query)
        return self.host_url._replace(path=parsed.path, query=urlencode(params))

    def request(self, method, url, data=None, permission_hint=None):
        """Perform one API call on the authenticated session.

        This does not go through ansible.hub's make_request: its wait for a 202
        task gives up after about 15 seconds, and after a 403 it makes a second
        request whose own failure would hide the first. A task is returned to
        the caller instead, and every error names the request that failed.

        :param permission_hint: Message to fail with on HTTP 403.
        :return: ``{"status_code": int, "json": parsed body}``.
        """
        body = None if data is None else json.dumps(data)
        path = display_path(url)
        try:
            response = self.session.open(method, url.geturl(), data=body, timeout=self.request_timeout)
        except HTTPError as e:
            if e.code == 403 and permission_hint:
                self.fail_json(msg=f"{permission_hint} ({method} {path} returned HTTP 403).")
            self.fail_json(
                msg=f"{method} {path} returned HTTP {e.code}: {self._error_detail(e)}",
                status=e.code,
            )
        except Exception as e:
            self.fail_json(msg=f"{method} {path} failed: {e}")
        raw = response.read()
        try:
            payload = json.loads(raw) if raw else {}
        except ValueError:
            self.fail_json(msg=f"{method} {path} did not return JSON.")
        return {"status_code": response.status, "json": payload}

    def _error_detail(self, error):
        """Return the error an HTTP error response describes, without secrets."""
        try:
            raw = error.read()
        except Exception:
            raw = b""
        try:
            payload = json.loads(raw)
        except ValueError:
            payload = raw.decode("utf-8", "replace") if raw else error.reason
        if isinstance(payload, dict) and "detail" in payload:
            payload = payload["detail"]
        elif isinstance(payload, dict) and payload.get("errors"):
            payload = "; ".join(str(err.get("detail") or err.get("title") or err) for err in payload["errors"])
        text = str(remove_values(payload, self.no_log_values))
        return text if len(text) <= 500 else text[:500] + "...(truncated)"

    def get_all(self, url):
        """Return every item of a paginated pulp or galaxy listing."""
        params = dict(parse_qsl(url.query))
        params.setdefault("limit", str(PAGE_SIZE))
        params.setdefault("offset", "0")
        url = url._replace(query=urlencode(params))
        items = []
        seen = set()
        while url is not None:
            if url.geturl() in seen:
                self.fail_json(msg=f"Pagination of {display_path(url)} did not advance.")
            seen.add(url.geturl())
            body = self.request("GET", url)["json"]
            if "results" in body:
                items.extend(body["results"])
                next_link = body.get("next")
            elif "data" in body:
                items.extend(body["data"])
                next_link = (body.get("links") or {}).get("next")
            else:
                self.fail_json(msg=f"Unexpected listing format from {display_path(url)}.")
            url = self.href_url(next_link) if next_link else None
        return items

    def container_repositories(self, names=None, types=(PUSH_REPOSITORY, SYNCED_REPOSITORY)):
        """Return the container repositories of the given pulp types, by name.

        :param names: Only these repositories; every one of them must exist.
        :param types: ``container-push`` (pushed images) and/or ``container``
                      (synced from a remote registry).
        """
        repositories = []
        for repository_type in types:
            url = self.build_pulp_url(
                f"repositories/container/{repository_type}",
                query_params={"fields": REPOSITORY_FIELDS, "ordering": "name"},
            )
            for repository in self.get_all(url):
                repository["repository_type"] = repository_type
                repositories.append(repository)
        if names is None:
            return repositories
        by_name = dict((repository["name"], repository) for repository in repositories)
        missing = [name for name in names if name not in by_name]
        if missing:
            self.fail_json(
                msg="Container repositories not found: {}.".format(", ".join(missing)),
                missing=missing,
            )
        return [by_name[name] for name in sorted(set(names))]

    def dispatch(self, method, href, data=None, permission_hint=None):
        """Send a request that may start a pulp task; return the task href, or None.

        Pulp answers 202 with a task. A synchronous 200 (pulpcore 3.105 answers a
        PATCH that changes nothing this way) has no task to wait for.
        """
        url = href if hasattr(href, "geturl") else self.href_url(href)
        response = self.request(method, url, data=data, permission_hint=permission_hint)
        if response["status_code"] == 202:
            task = (response["json"] or {}).get("task")
            if not task:
                self.fail_json(msg=f"{method} {display_path(url)} returned 202 without a task.")
            return task
        return None

    def wait_for_tasks(self, task_hrefs, interval=None, timeout=None):
        """Poll pulp tasks until all have finished; fail if any did not complete.

        Every poll is a short GET, so a slow task never holds a request open.

        :return: The final task objects, in the order given.
        """
        interval = self.params["interval"] if interval is None else interval
        timeout = self.params["timeout"] if timeout is None else timeout
        deadline = None if timeout is None else time.time() + timeout
        finished = {}
        pending = [href for href in task_hrefs if href]
        while pending:
            for href in list(pending):
                task = self.request("GET", self.href_url(href))["json"]
                state = task.get("state")
                if state in TASK_FAILED_STATES:
                    error = (task.get("error") or {}).get("description") or "no error description"
                    self.fail_json(
                        msg="Pulp task {name} {state}: {error}".format(name=task.get("name", href), state=state, error=error),
                        task=task,
                    )
                if state in TASK_FINISHED_STATES:
                    finished[href] = task
                    pending.remove(href)
            if not pending:
                break
            if deadline is not None and time.time() >= deadline:
                self.fail_json(
                    msg=f"Timed out after {timeout} seconds waiting for {len(pending)} pulp task(s).",
                    tasks=pending,
                )
            time.sleep(interval)
        return [finished[href] for href in task_hrefs if href]


def display_path(url):
    """Return the path of a URL for a message; ansible.hub builds some without the leading slash."""
    return "/" + url.path.lstrip("/")


def progress_totals(task):
    """Return ``{code: done}`` from a pulp task's progress reports."""
    totals = {}
    for report in task.get("progress_reports") or []:
        code = report.get("code") or report.get("message")
        totals[code] = totals.get(code, 0) + (report.get("done") or 0)
    return totals
