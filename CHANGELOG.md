# Silexdata Aap Release Notes

**Topics**

- <a href="#v1-0-0">v1\.0\.0</a>
    - <a href="#release-summary">Release Summary</a>
    - <a href="#major-changes">Major Changes</a>
    - <a href="#new-modules">New Modules</a>

<a id="v1-0-0"></a>
## v1\.0\.0

<a id="release-summary"></a>
### Release Summary

Initial release of the silexdata\.aap Ansible Collection\.

<a id="major-changes"></a>
### Major Changes

* Initial release\, with Private Automation Hub maintenance modules for execution environment repository retention\, untagged image pruning\, orphan cleanup and repair\.

<a id="new-modules"></a>
### New Modules

* silexdata\.aap\.ah\_ee\_image\_prune \- Remove untagged images from Private Automation Hub execution environment repositories\.
* silexdata\.aap\.ah\_ee\_repository\_retention \- Limit the versions kept by Private Automation Hub execution environment repositories\.
* silexdata\.aap\.ah\_orphan\_cleanup \- Delete orphaned content from Private Automation Hub\.
* silexdata\.aap\.ah\_repair \- Verify and repair the stored files of Private Automation Hub\.
