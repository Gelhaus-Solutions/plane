# Copyright (c) 2023-present Plane Software, Inc. and contributors
# SPDX-License-Identifier: AGPL-3.0-only
# See the LICENSE file for details.

"""Epics on the public API (E11): the app's endpoints behind an API key, so agents and scripts read and build epics,
waves and status updates with the same rules."""

from plane.app.views.epic.base import (
    EpicUpdatesEndpoint,
    EpicWaveDetailEndpoint,
    EpicWavesEndpoint,
    ProjectEpicConvertEndpoint,
    ProjectEpicDetailEndpoint,
    ProjectEpicsEndpoint,
    WorkspaceEpicsEndpoint,
)

from .dashboard import PublicAPI


class WorkspaceEpicsAPIEndpoint(PublicAPI, WorkspaceEpicsEndpoint):
    pass


class ProjectEpicsAPIEndpoint(PublicAPI, ProjectEpicsEndpoint):
    pass


class ProjectEpicDetailAPIEndpoint(PublicAPI, ProjectEpicDetailEndpoint):
    pass


class ProjectEpicConvertAPIEndpoint(PublicAPI, ProjectEpicConvertEndpoint):
    pass


class EpicUpdatesAPIEndpoint(PublicAPI, EpicUpdatesEndpoint):
    pass


class EpicWavesAPIEndpoint(PublicAPI, EpicWavesEndpoint):
    pass


class EpicWaveDetailAPIEndpoint(PublicAPI, EpicWaveDetailEndpoint):
    pass
