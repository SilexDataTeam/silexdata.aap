<!--
SPDX-FileCopyrightText: Silex Data Solutions
SPDX-License-Identifier: Apache-2.0
-->

# setup_aap integration target

The setup role every module target in this collection declares as a
`meta/main.yml` dependency. It:

1. Normalizes the shared `setup_aap_*` variables: the hub URL (the hub
   itself, or the AAP gateway in front of it), and a token or a username and
   password of a hub superuser.
2. Probes the hub's unauthenticated pulp status endpoint and records
   `setup_aap_service_available`. That is true only when the hub answers
   and credentials were given.
3. When the hub cannot be tested, either fails the run (when
   `setup_aap_require_service` is `true`) or prints a warning containing the
   `SETUP_SERVICE_UNAVAILABLE` marker token, which CI turns into a native
   warning annotation.

Argument-validation tests always run. Tests that need the hub are gated on
`setup_aap_service_available`, and tests that change it also on
`setup_aap_allow_changes`. Those only change repositories they create under
`setup_aap_test_namespace`, except for orphan cleanup and repair, which act on
the whole hub.

## Running the live tests

Set the variables in `tests/integration/integration_config.yml` (see
`tests/integration/integration_config.yml.template`), or export the `AAP_*`
environment variables that `antsibull-nox.toml` maps to them.
