# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.


# The history entries of a discovered-from link made together with the work item. The web app reads this comment to
# say "filed this while working on ...".
FILED_COMMENT = "filed with a discovered_from relation"


def get_inverse_relation(relation_type):
    relation_mapping = {
        "start_after": "start_before",
        "finish_after": "finish_before",
        "blocked_by": "blocking",
        "blocking": "blocked_by",
        "start_before": "start_after",
        "finish_before": "finish_after",
        "implemented_by": "implements",
        "implements": "implemented_by",
        "discovered_from": "discovered",
        "discovered": "discovered_from",
    }
    return relation_mapping.get(relation_type, relation_type)


def get_actual_relation(relation_type):
    # This function is used to get the actual relation type which is stored in database
    actual_relation = {
        "start_after": "start_before",
        "finish_after": "finish_before",
        "blocking": "blocked_by",
        "blocked_by": "blocked_by",
        "start_before": "start_before",
        "finish_before": "finish_before",
        "implemented_by": "implemented_by",
        "implements": "implemented_by",
        "discovered_from": "discovered_from",
        "discovered": "discovered_from",
    }

    return actual_relation.get(relation_type, relation_type)
