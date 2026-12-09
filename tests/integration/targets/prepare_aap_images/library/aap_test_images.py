#!/usr/bin/python

# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

DOCUMENTATION = r"""
---
module: aap_test_images
short_description: Create or delete the integration tests' execution environment repository
description:
  - Test helper, not part of the collection. With O(state=present), deletes the repository, then pushes a fixed set
    of tiny OCI images to it through the hub's container registry API, so that it holds known tagged and untagged
    images. With O(state=absent), deletes the repository. With O(state=info), returns the digests of the images in
    its latest version.
  - The images are built here, byte for byte, so their digests are known.
options:
  hostname:
    description: The hub, or the AAP gateway in front of it.
    type: str
    required: true
  username:
    description: A hub superuser. Give O(username) and O(password), or O(token).
    type: str
  password:
    description: Its password.
    type: str
  token:
    description: A hub token or, behind the AAP gateway, a gateway OAuth2 token of a superuser.
    type: str
  validate_certs:
    description: Verify TLS certificates.
    type: bool
    default: true
  repository:
    description: The repository, for example V(silexdata-aap-test/prune).
    type: str
    required: true
  state:
    description: Whether the repository should exist with the test images.
    type: str
    choices: [present, absent, info]
    default: present
"""

RETURN = r"""
---
untagged:
  description: Digests of the images left untagged, which a prune removes.
  returned: state=present
  type: list
  elements: str
in_use:
  description: Digests of the tagged images and of the images their manifest lists contain.
  returned: state=present
  type: list
  elements: str
listed_by_untagged:
  description: Digests of the images only the untagged manifest list contains.
  returned: state=present
  type: list
  elements: str
digests:
  description: Digests of every image in the repository's latest version.
  returned: state=info
  type: list
  elements: str
"""

import base64
import hashlib
import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit

from ansible.module_utils.basic import AnsibleModule
from ansible.module_utils.urls import Request

OCI_MANIFEST = "application/vnd.oci.image.manifest.v1+json"
OCI_INDEX = "application/vnd.oci.image.index.v1+json"
OCI_CONFIG = "application/vnd.oci.image.config.v1+json"
OCI_LAYER = "application/vnd.oci.image.layer.v1.tar"
PULP = "/api/galaxy/pulp/api/v3/"
LAYER = b"silexdata.aap integration test layer\n"


def compact(document):
    return json.dumps(document, sort_keys=True, separators=(",", ":")).encode()


def sha256(data):
    return "sha256:" + hashlib.sha256(data).hexdigest()


class Hub:
    def __init__(self, module):
        params = module.params
        self.module = module
        self.base = params["hostname"].rstrip("/")
        if not self.base.startswith(("http://", "https://")):
            self.base = "https://" + self.base
        self.session = Request(validate_certs=params["validate_certs"], timeout=60)
        self.registry_auth = None
        if params["username"]:
            credentials = "{0}:{1}".format(params["username"], params["password"]).encode()
            candidates = ["Basic " + base64.b64encode(credentials).decode()]
        else:
            # A gateway token is sent as Bearer, a hub token as Token.
            candidates = ["Bearer " + params["token"], "Token " + params["token"]]
        self.auth = None
        for candidate in candidates:
            if self.accepted(candidate):
                self.auth = candidate
                return
        module.fail_json(msg="The hub rejected the credentials.")

    def accepted(self, authorization):
        try:
            response = self.session.open(
                "GET", self.url("/api/galaxy/_ui/v1/me/"), headers={"Authorization": authorization, "Accept": "application/json"}
            )
        except HTTPError as e:
            if e.code in (401, 403):
                return False
            raise
        user = json.loads(response.read())
        return not user.get("is_anonymous") and bool(user.get("username"))

    def url(self, path_or_url):
        """A URL on the configured host, keeping only the path and query of a link."""
        parts = urlsplit(path_or_url)
        return self.base + parts.path + ("?" + parts.query if parts.query else "")

    def open(self, method, path, data=None, headers=None, auth=None):
        all_headers = {"Authorization": auth or self.auth}
        all_headers.update(headers or {})
        try:
            return self.session.open(method, self.url(path), data=data, headers=all_headers)
        except HTTPError as e:
            body = e.read()[:500]
            self.module.fail_json(msg="{0} {1} returned HTTP {2}: {3}".format(method, path, e.code, body))

    def api(self, method, path):
        response = self.open(method, path, headers={"Accept": "application/json"})
        raw = response.read()
        return json.loads(raw) if raw else {}

    # Repository deletion -------------------------------------------------

    def delete_repository(self, repository):
        path = "/api/galaxy/v3/plugin/execution-environments/repositories/{0}/".format(repository)
        try:
            response = self.session.open("DELETE", self.url(path), headers={"Authorization": self.auth, "Accept": "application/json"})
        except HTTPError as e:
            if e.code == 404:
                return False
            self.module.fail_json(msg="DELETE {0} returned HTTP {1}: {2}".format(path, e.code, e.read()[:500]))
        raw = response.read()
        task = (json.loads(raw) if raw else {}).get("task")
        if task:
            self.wait(task)
        return True

    def wait(self, task_href):
        deadline = time.time() + 300
        while time.time() < deadline:
            task = self.api("GET", task_href)
            if task.get("state") == "completed":
                return
            if task.get("state") in ("failed", "canceled"):
                self.module.fail_json(msg="Task {0} {1}: {2}".format(task_href, task.get("state"), task.get("error")))
            time.sleep(1)
        self.module.fail_json(msg="Timed out waiting for task {0}".format(task_href))

    def digests(self, repository):
        query = urlencode({"name": repository, "fields": "latest_version_href"})
        found = self.api("GET", PULP + "repositories/container/container-push/?" + query)["results"]
        if not found:
            self.module.fail_json(msg="Repository {0} not found.".format(repository))
        query = urlencode({"repository_version": found[0]["latest_version_href"], "fields": "digest", "limit": 1000})
        return sorted(item["digest"] for item in self.api("GET", PULP + "content/container/manifests/?" + query)["results"])

    # Registry pushes -----------------------------------------------------

    def login(self, repository):
        """Authenticate to the registry the way its /v2/ challenge asks."""
        try:
            self.session.open("GET", self.url("/v2/"))
            self.registry_auth = self.auth
            return
        except HTTPError as e:
            if e.code != 401:
                self.module.fail_json(msg="GET /v2/ returned HTTP {0}".format(e.code))
            challenge = e.headers.get("WWW-Authenticate", "")
        if not challenge.lower().startswith("bearer"):
            self.registry_auth = self.auth
            return
        params = dict(re.findall(r'(\w+)="([^"]*)"', challenge))
        query = urlencode({"service": params.get("service", ""), "scope": "repository:{0}:pull,push".format(repository)})
        response = self.open("GET", urlsplit(params["realm"]).path + "?" + query)
        token = json.loads(response.read())
        self.registry_auth = "Bearer " + (token.get("token") or token.get("access_token"))

    def push_blob(self, repository, data):
        digest = sha256(data)
        response = self.open(
            "POST",
            "/v2/{0}/blobs/uploads/".format(repository),
            data=b"",
            headers={"Content-Length": "0"},
            auth=self.registry_auth,
        )
        location = response.headers["Location"]
        separator = "&" if "?" in location else "?"
        self.open(
            "PUT",
            location + separator + urlencode({"digest": digest}),
            data=data,
            headers={"Content-Type": "application/octet-stream"},
            auth=self.registry_auth,
        )
        return digest

    def push_manifest(self, repository, reference, media_type, data):
        self.open(
            "PUT",
            "/v2/{0}/manifests/{1}".format(repository, reference),
            data=data,
            headers={"Content-Type": media_type},
            auth=self.registry_auth,
        )
        return sha256(data)

    def image(self, repository, label, architecture):
        """Push an image's blobs; return its manifest, not yet pushed."""
        layer = self.push_blob(repository, LAYER)
        config = compact(
            {
                "architecture": architecture,
                "os": "linux",
                "config": {"Labels": {"org.silexdata.aap.test": label}},
                "rootfs": {"type": "layers", "diff_ids": [layer]},
            }
        )
        config_digest = self.push_blob(repository, config)
        return compact(
            {
                "schemaVersion": 2,
                "mediaType": OCI_MANIFEST,
                "config": {"mediaType": OCI_CONFIG, "digest": config_digest, "size": len(config)},
                "layers": [{"mediaType": OCI_LAYER, "digest": layer, "size": len(LAYER)}],
            }
        )

    def manifest_list(self, repository, tag, label):
        """Push an amd64 + arm64 manifest list as ``tag``; return (list digest, child digests)."""
        children = []
        entries = []
        for architecture in ("amd64", "arm64"):
            manifest = self.image(repository, "{0}-{1}".format(label, architecture), architecture)
            digest = sha256(manifest)
            self.push_manifest(repository, digest, OCI_MANIFEST, manifest)
            children.append(digest)
            entries.append(
                {"mediaType": OCI_MANIFEST, "digest": digest, "size": len(manifest), "platform": {"architecture": architecture, "os": "linux"}}
            )
        index = compact({"schemaVersion": 2, "mediaType": OCI_INDEX, "manifests": entries})
        return self.push_manifest(repository, tag, OCI_INDEX, index), children


def main():
    module = AnsibleModule(
        argument_spec=dict(
            hostname=dict(type="str", required=True),
            username=dict(type="str"),
            password=dict(type="str", no_log=True),
            token=dict(type="str", no_log=True),
            validate_certs=dict(type="bool", default=True),
            repository=dict(type="str", required=True),
            state=dict(type="str", choices=["present", "absent", "info"], default="present"),
        ),
        required_one_of=[("username", "token")],
        required_together=[("username", "password")],
    )
    hub = Hub(module)
    repository = module.params["repository"]
    if module.params["state"] == "info":
        module.exit_json(changed=False, digests=hub.digests(repository))
    deleted = hub.delete_repository(repository)
    if module.params["state"] == "absent":
        module.exit_json(changed=deleted)

    hub.login(repository)
    # "old" is tagged latest, then "new" takes the tag: "old" is left untagged.
    old = hub.push_manifest(repository, "latest", OCI_MANIFEST, hub.image(repository, "old", "amd64"))
    new = hub.push_manifest(repository, "latest", OCI_MANIFEST, hub.image(repository, "new", "amd64"))
    # The same for two manifest lists sharing the tag "multi".
    old_list, old_children = hub.manifest_list(repository, "multi", "old-multi")
    new_list, new_children = hub.manifest_list(repository, "multi", "multi")
    module.exit_json(
        changed=True,
        untagged=sorted([old, old_list]),
        in_use=sorted([new, new_list] + new_children),
        listed_by_untagged=sorted(old_children),
    )


if __name__ == "__main__":
    main()
