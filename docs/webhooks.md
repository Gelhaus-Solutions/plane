# Webhooks

One delivery per write, sent as a `POST` with a JSON body to the webhook's URL.

```json
{
  "event": "issue",
  "action": "updated",
  "webhook_id": "...",
  "workspace_id": "...",
  "workspace_slug": "acme",
  "sequence": 12,
  "data": { "...": "the object as it is now; only its id on a delete" },
  "activity": {
    "field": "name",
    "old_value": "First",
    "new_value": "Second",
    "actor": { "...": "..." },
    "changes": { "name": { "old": "First", "new": "Second" } }
  }
}
```

- `activity.changes` holds every field the write changed. `field`, `old_value` and `new_value` are filled only when
  exactly one field changed (and empty on a create or a delete).
- `action` is `created`, `updated` or `deleted`.
- `sequence` counts the deliveries of one object (a work item, a cycle) from 1. A delivery whose number is not above
  the highest you have seen for that object is stale: drop it. A number that never arrives is a delivery you missed.
  Every retry of a delivery carries the same number.

## Verifying a delivery

| Header | Value |
|---|---|
| `X-Plane-Timestamp` | Unix seconds the attempt was signed at. |
| `X-Plane-Signature-256` | `t=<timestamp>,v1=<hex>`, where `<hex>` is the HMAC-SHA256 of `<timestamp>.<raw body>` with the webhook's secret key. |
| `X-Plane-Signature` | HMAC-SHA256 of the raw body alone. Deprecated: it carries no time, so a captured delivery can be replayed. It goes in a later release. |

Verify against the raw bytes of the body, not a re-serialised copy. Reject a delivery whose timestamp is more than five
minutes from your clock; a retry is signed afresh with a new timestamp.

```python
import hashlib, hmac, time

def verify(secret: str, raw_body: bytes, header: str, tolerance: int = 300) -> bool:
    parts = dict(item.split("=", 1) for item in header.split(","))
    timestamp, signature = parts["t"], parts["v1"]
    if abs(time.time() - int(timestamp)) > tolerance:
        return False
    expected = hmac.new(secret.encode(), timestamp.encode() + b"." + raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)
```
