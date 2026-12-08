# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The permission catalogue names every check the API's routes make.

A new endpoint, or a changed rule on one, fails here until
app/permissions/endpoints.py (and catalogue.py for a new action) says so.
"""

# Python imports
from pathlib import Path

# Third party imports
import pytest

# Module imports
import plane
from plane.app.permissions.catalogue import ACCOUNT, PERMISSIONS, PUBLIC
from plane.app.permissions.endpoints import ENDPOINTS, At
from plane.tests.permission_gates import World, endpoint_gate, routed_endpoints

MARKERS = (PUBLIC, ACCOUNT)


def catalogued(endpoints):
    """{(view, handler): entry} for the routed handlers, a view-wide marker spread over them"""
    entries = {}
    for view, handlers in ENDPOINTS.items():
        if isinstance(handlers, str):
            handlers = {handler: handlers for name, handler in endpoints if name == view}
            assert handlers, f"{view} is catalogued but not routed"
        entries.update({(view, handler): entry for handler, entry in handlers.items()})
    return entries


@pytest.fixture
def served(db):
    """{(view, handler): rules of its routes}, without the actions a viewset refuses"""
    world = World()
    rules = {}
    for (view, handler), routes in routed_endpoints().items():
        found = {endpoint_gate(world, method, route, cls, actions, handler) for method, route, cls, actions in routes}
        found.discard(None)
        if found:
            rules[(view, handler)] = found
    return rules


def test_every_served_endpoint_is_catalogued(served):
    entries = catalogued(served)
    assert sorted(set(served) - set(entries)) == [], "endpoints missing from app/permissions/endpoints.py"
    assert sorted(set(entries) - set(served)) == [], "entries without a served endpoint"


def test_every_endpoint_applies_the_rule_the_catalogue_gives(served):
    wrong = []
    for key, entry in catalogued(served).items():
        if key not in served:
            continue
        if isinstance(entry, At):
            expected = entry.rule
        elif entry in MARKERS:
            expected = entry
        else:
            # An unknown name is the next test's finding
            expected = PERMISSIONS[entry].rule if entry in PERMISSIONS else None
        if served[key] != {expected}:
            wrong.append(f"{key[0]}.{key[1]}: applies {sorted(served[key])}, catalogued {expected}")
    assert wrong == []


def test_every_entry_names_a_permission_and_every_permission_is_checked():
    used = set()
    for view, handlers in ENDPOINTS.items():
        if isinstance(handlers, str):
            assert handlers in MARKERS, f"{view}: only PUBLIC or ACCOUNT may cover a whole view"
            continue
        for handler, entry in handlers.items():
            if entry in MARKERS:
                continue
            name = entry.permission if isinstance(entry, At) else entry
            assert name in PERMISSIONS, f"{view}.{handler} checks {name}, which the catalogue lacks"
            if isinstance(entry, At):
                assert entry.rule != PERMISSIONS[name].rule, f"{view}.{handler}: at() repeats the rule of {name}"
            used.add(name)

    inline = {name for name, permission in PERMISSIONS.items() if permission.checked_in}
    assert sorted(set(PERMISSIONS) - used - inline) == [], "permissions nothing checks"
    assert sorted(inline & used) == [], "permissions marked as checked inside a handler that a route checks"
    root = Path(plane.__file__).parent
    for name in inline:
        assert (root / PERMISSIONS[name].checked_in).is_file(), f"{name}: no file {PERMISSIONS[name].checked_in}"
