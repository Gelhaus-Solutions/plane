# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""The code link's pure parts (E33): which identifiers a text names, and the signature of a delivery."""

import hashlib
import hmac

import pytest

from plane.utils.code_link import extract_identifiers
from plane.utils.github_app import sign, valid_signature


@pytest.mark.unit
class TestIdentifiers:
    def test_a_branch_of_the_branch_name_skill(self):
        assert extract_identifiers("feat/plane-255-github-app", any_case=True) == [("PLANE", 255)]

    def test_a_branch_in_capitals_and_a_longer_project_key(self):
        assert extract_identifiers("fix/WEB2-1146-relative-config", any_case=True) == [("WEB2", 1146)]

    def test_a_commit_message_names_several_items_once_each_in_order(self):
        message = "feat(api): link by identifier (PLANE-256, PLANE-255)\n\nAlso PLANE-256 and PLANE-9."
        assert extract_identifiers(message) == [("PLANE", 256), ("PLANE", 255), ("PLANE", 9)]

    def test_free_text_matches_capitals_only(self):
        assert extract_identifiers("fix utf-8 and sha-256 handling") == []
        assert extract_identifiers("fix UTF-8 handling") == [("UTF", 8)]

    def test_a_pull_request_title_prefix(self):
        assert extract_identifiers("[PLANE-12] Add the thing") == [("PLANE", 12)]

    def test_part_of_a_longer_word_is_not_an_identifier(self):
        assert extract_identifiers("XPLANE-12x and ABC-1234567890 and abc_DEF-5", any_case=True) == []

    def test_nothing_to_find(self):
        assert extract_identifiers("") == []
        assert extract_identifiers(None) == []
        assert extract_identifiers("chore: bump the lockfile") == []


@pytest.mark.unit
class TestSignature:
    BODY = b'{"zen": "Keep it logically awesome."}'

    def test_the_signature_is_github_s_hmac_of_the_body(self):
        expected = "sha256=" + hmac.new(b"s3cret", self.BODY, hashlib.sha256).hexdigest()
        assert sign("s3cret", self.BODY) == expected

    def test_a_valid_signature_passes(self):
        assert valid_signature("s3cret", self.BODY, sign("s3cret", self.BODY))

    def test_a_changed_body_a_wrong_secret_or_a_wrong_scheme_fails(self):
        header = sign("s3cret", self.BODY)
        assert not valid_signature("s3cret", self.BODY + b" ", header)
        assert not valid_signature("other", self.BODY, header)
        assert not valid_signature("s3cret", self.BODY, header.replace("sha256=", "sha1="))

    def test_no_secret_or_no_header_never_validates(self):
        assert not valid_signature("", self.BODY, sign("", self.BODY))
        assert not valid_signature("s3cret", self.BODY, "")
        assert not valid_signature("s3cret", self.BODY, None)
