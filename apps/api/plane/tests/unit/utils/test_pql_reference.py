# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The PQL reference (README.md, served by get_pql_reference) names exactly the fields and functions the compiler
knows (E07, PLANE-100): a field or function added on one side and not the other fails here."""

import inspect
import re

import pytest

from plane.mcp.tools.catalog import PQL_README, pql_reference
from plane.utils.pql import compiler

TEXT = PQL_README.read_text()
# Functions the compiler handles by name outside its registries
OUTSIDE_REGISTRIES = ("related",)


def section(title):
    start = TEXT.index(f"## {title}")
    end = TEXT.find("\n## ", start + 1)
    return TEXT[start : end if end != -1 else len(TEXT)]


def documented_fields():
    names = set()
    for line in section("Fields").splitlines():
        if line.startswith("| `"):
            first_cell = line.split("|")[1]
            names |= {token.split("[")[0].lower() for token in re.findall(r"`([^`]+)`", first_cell)}
    return names


def documented_functions():
    return {name.lower() for name in re.findall(r"`(\w+)\(", section("Functions"))}


@pytest.mark.unit
def test_every_field_the_compiler_knows_is_documented_and_no_other():
    assert documented_fields() == {name.lower() for name in compiler.FIELD_NAMES}


@pytest.mark.unit
def test_every_function_the_compiler_knows_is_documented_and_no_other():
    known = set(compiler.VALUE_FUNCTIONS) | set(compiler.PREDICATES) | set(compiler.RELATION_FUNCTIONS)
    source = inspect.getsource(compiler)
    known |= {name for name in OUTSIDE_REGISTRIES if f'== "{name}"' in source}
    assert documented_functions() == known


@pytest.mark.unit
def test_the_unavailable_fields_are_named_as_such():
    unavailable = [field.name for field in compiler.FIELDS.values() if isinstance(field, compiler._UnavailableField)]
    assert unavailable and all(f"`{name}`" in section("Fields") for name in unavailable)


@pytest.mark.unit
def test_get_pql_reference_serves_the_same_text():
    full = pql_reference(None, {"detail": "full"})["reference"]
    brief = pql_reference(None, {"detail": "brief"})["reference"]
    assert section("Fields").strip() in full and "## Functions" in full
    assert "## Fields" in brief and "## Functions" not in brief
