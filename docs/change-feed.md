# Change feed

Work items that changed after a cursor.

```
GET /api/v1/workspaces/<slug>/work-items/changes/
GET /api/v1/workspaces/<slug>/projects/<project id>/work-items/changes/
```

| Parameter | Meaning |
|---|---|
| `cursor` | `next_cursor` of the previous page. |
| `since` | ISO 8601 moment with an offset, to start in the past. Ignored when `cursor` is given. |
| `limit` | Changes per page, up to 1000 (default 100). |
| `fields`, `expand` | As on the work item lists. |

Without `cursor` and `since` the answer is empty and `next_cursor` is now: start there, then poll with the cursor you
are given. The response is `{results, next_cursor, has_more}`; keep `next_cursor` even when `results` is empty.

Each result is `{model, id, project_id, action, changed_at, object}`. `action` is `upsert` (a create or an update; `object`
is the work item as it is now) or `delete` (`object` is null). A work item that changed several times between two
reads comes once.

Only changes older than five seconds are returned, so a write that commits late does not fall behind a cursor that has
already passed it. A write that does not touch `updated_at` (a raw `update()` without it) is not seen. You see the
projects you are a member of; a restricted guest sees the work items they created.

To filter any work item list by time, use `updatedAt` in `pql`: with a time of day (`updatedAt > "2026-12-06T10:00:00Z"`)
it compares the moment, with a date alone the whole day.
