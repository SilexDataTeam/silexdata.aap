# Copyright (c) 2026, Silex Data Solutions <info@silexdata.com>
# GNU General Public License v3.0+ (see LICENSES/GPL-3.0-or-later.txt or https://www.gnu.org/licenses/gpl-3.0.txt)
# SPDX-FileCopyrightText: 2026 Silex Data Solutions <info@silexdata.com>
# SPDX-License-Identifier: GPL-3.0-or-later

from __future__ import absolute_import, division, print_function

__metaclass__ = type

import pytest
from ansible_collections.silexdata.aap.plugins.modules import ah_ee_image_prune as module
from ansible_collections.silexdata.aap.plugins.modules.ah_ee_image_prune import untagged_digests
from ansible_collections.silexdata.aap.tests.unit.plugins.conftest import PULP, Tasks, page, reply, repository, task_href

PUSH = PULP + "repositories/container/container-push/"
SYNCED = PULP + "repositories/container/container/"
MANIFESTS = PULP + "content/container/manifests/"
TAGS = PULP + "content/container/tags/"
REMOVE = repository("ns/ee")["pulp_href"] + "remove_image/"


def manifest(name, listed=()):
    return {
        "pulp_href": f"{MANIFESTS}{name}/",
        "digest": "sha256:" + name,
        "listed_manifests": [f"{MANIFESTS}{child}/" for child in listed],
    }


def href(name):
    return manifest(name)["pulp_href"]


# A repository version with:
#   tagged       an image a tag points to
#   old          an image whose tag moved on
#   multi        a tagged manifest list of arm and amd
#   old-multi    an untagged manifest list of old-arm and old-amd
#   shared       listed by both the tagged and the untagged list
CONTENT = [
    manifest("tagged"),
    manifest("old"),
    manifest("multi", listed=("arm", "amd", "shared")),
    manifest("arm"),
    manifest("amd"),
    manifest("old-multi", listed=("old-arm", "old-amd", "shared")),
    manifest("old-arm"),
    manifest("old-amd"),
    manifest("shared"),
]
TAGGED = [href("tagged"), href("multi")]


def test_untagged_images_exclude_tagged_lists_children_and_untagged_lists_children():
    assert untagged_digests(CONTENT, TAGGED) == ["sha256:old", "sha256:old-multi"]


def test_nested_lists_are_followed():
    content = [manifest("index", listed=("inner",)), manifest("inner", listed=("leaf",)), manifest("leaf"), manifest("stray")]
    assert untagged_digests(content, [href("index")]) == ["sha256:stray"]
    assert untagged_digests(content, []) == ["sha256:index", "sha256:stray"]


def test_nothing_untagged():
    assert untagged_digests([manifest("a")], [href("a")]) == []


@pytest.fixture
def hub_with_content(hub):
    hub.standalone()
    hub.on("GET", PUSH, reply(200, page([repository("ns/ee"), repository("empty", version=0), repository("clean")])))
    hub.on("GET", SYNCED, reply(200, page([repository("mirror", "container")])))

    def manifests(request):
        if request.query["repository_version"] == repository("ns/ee")["latest_version_href"]:
            return 200, page(CONTENT), None
        return 200, page([manifest("only")]), None

    def tags(request):
        if request.query["repository_version"] == repository("ns/ee")["latest_version_href"]:
            return 200, page([{"tagged_manifest": h} for h in TAGGED]), None
        return 200, page([{"tagged_manifest": href("only")}]), None

    hub.on("GET", MANIFESTS, manifests)
    hub.on("GET", TAGS, tags)
    tasks = Tasks(hub)
    hub.on("POST", REMOVE, tasks.dispatch)
    return hub


def test_removes_untagged_images_from_every_pushed_repository(hub_with_content, run_module):
    failed, result = run_module(module, {})
    assert not failed, result
    assert result["changed"] is True
    assert result["images"] == {"ns/ee": ["sha256:old", "sha256:old-multi"]}
    assert [r.data for r in hub_with_content.sent("POST", REMOVE)] == [{"digest": "sha256:old"}, {"digest": "sha256:old-multi"}]
    assert result["tasks"] == [task_href(1), task_href(2)]
    # Synced repositories are not even listed when no name is given.
    assert not hub_with_content.sent("GET", SYNCED)
    # The listings are of each repository's latest version, with only the fields used.
    listing = hub_with_content.sent("GET", MANIFESTS)[0]
    assert listing.query["fields"] == "pulp_href,digest,listed_manifests"
    # A repository with no version has nothing to list.
    assert len(hub_with_content.sent("GET", MANIFESTS)) == 2


def test_check_mode_lists_without_removing(hub_with_content, run_module):
    failed, result = run_module(module, {}, check_mode=True)
    assert not failed, result
    assert result["changed"] is True
    assert result["images"] == {"ns/ee": ["sha256:old", "sha256:old-multi"]}
    assert not hub_with_content.sent("POST", REMOVE)
    assert result["tasks"] == []


def test_nothing_to_remove(hub_with_content, run_module):
    failed, result = run_module(module, {"name": ["clean"]})
    assert not failed, result
    assert result == {"changed": False, "images": {}, "tasks": []}


def test_named_synced_repository_fails(hub_with_content, run_module):
    failed, result = run_module(module, {"name": ["ns/ee", "mirror"]})
    assert failed
    assert result["msg"] == "Only pushed repositories can be pruned; these are synced from a remote registry: mirror."
    assert not hub_with_content.sent("POST", REMOVE)


def test_unknown_repository_fails(hub_with_content, run_module):
    failed, result = run_module(module, {"name": ["nope"]})
    assert failed
    assert result["msg"] == "Container repositories not found: nope."
