# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

from .agent_session import urlpatterns as agent_session_patterns
from .asset import urlpatterns as asset_patterns
from .creation_rules import urlpatterns as creation_rules_patterns
from .cycle import urlpatterns as cycle_patterns
from .dashboard import urlpatterns as dashboard_patterns
from .epic import urlpatterns as epic_patterns
from .intake import urlpatterns as intake_patterns
from .label import urlpatterns as label_patterns
from .member import urlpatterns as member_patterns
from .module import urlpatterns as module_patterns
from .page import urlpatterns as page_patterns
from .priority import urlpatterns as priority_patterns
from .project import urlpatterns as project_patterns
from .property import urlpatterns as property_patterns
from .state import urlpatterns as state_patterns
from .user import urlpatterns as user_patterns
from .work_item import urlpatterns as work_item_patterns
from .invite import urlpatterns as invite_patterns
from .sticky import urlpatterns as sticky_patterns

urlpatterns = [
    *agent_session_patterns,
    *asset_patterns,
    *creation_rules_patterns,
    *cycle_patterns,
    *dashboard_patterns,
    *epic_patterns,
    *intake_patterns,
    *label_patterns,
    *member_patterns,
    *module_patterns,
    *page_patterns,
    *priority_patterns,
    *project_patterns,
    *property_patterns,
    *state_patterns,
    *user_patterns,
    *work_item_patterns,
    *invite_patterns,
    *sticky_patterns,
]
