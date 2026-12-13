# plane-mcp-bridge

Connects an agent harness's stdio MCP client to Plane's `/mcp` as one agent session (roadmap E28). The harness
starts it as its `plane` MCP server; it registers a session with the harness bot's key and forwards every MCP
message to `/mcp` with the session's own token, so every write in Plane names the session that made it. It beats
every five minutes and ends the session when the harness closes its input, unless it joined a session another
process held live (a tool started inside that session), which it leaves to that process. If registration fails, it acts as the bot
itself, so the tools keep working, and registers again soon. A message Plane could not take (the connection refused
or reset, 502 to 504 during a deploy) is tried again for about 15 seconds; the error after that names the cause.

Standard-library Python 3.9 or later; nothing to install.

## Claude Code

Create the harness bot (one per harness, for example "Claude") in the workspace, add it to the projects it works in,
issue it a key, and store the key in a file only you can read, such as `~/.config/plane/claude-bot-key`. Then point
the `plane` MCP server at the bridge:

```json
"plane": {
  "type": "stdio",
  "command": "python3",
  "args": ["/path/to/plane/tools/mcp-bridge/plane-mcp-bridge"],
  "env": {
    "PLANE_BASE_URL": "https://plane.example.com",
    "PLANE_WORKSPACE": "your-workspace",
    "PLANE_BOT_KEY_FILE": "~/.config/plane/claude-bot-key"
  }
}
```

When Plane is reached through something that may be down when the harness starts, such as a credential proxy's
tunnel, start `plane-mcp` instead: it waits for `PLANE_MCP_WAIT_URL` with backoff (about 25 seconds) and runs the
bridge under `PLANE_MCP_WRAPPER`, or says in one line what did not answer.

```json
"command": "/path/to/plane/tools/mcp-bridge/plane-mcp",
"env": {"PLANE_MCP_WAIT_URL": "http://127.0.0.1:8200/health", "PLANE_MCP_WRAPPER": "proxy-run", "...": "..."}
```

Claude Code gives the bridge `CLAUDE_CODE_SESSION_ID`, `CLAUDE_PROJECT_DIR` and `AI_AGENT`, so the session is
registered with its id, its project directory, the host and git branch, and the Claude Code version. A resumed
session reopens the same record.

## Inbox channel

With `"PLANE_INBOX_CHANNEL": "1"` in its environment, the bridge reads the session's inbox every 30 seconds and
tells the session, as a Claude Code channel, how many messages wait and each one's kind and work item key, never
their text. It names only messages from an agent, from Plane or from a member above guest; a guest's or an
outsider's wait for the agent to read its inbox. The agent reads them with `agent_inbox list` and acknowledges them with `agent_inbox ack`; the bridge
acknowledges nothing. Claude Code loads the channel only in an interactive session started with
`claude --dangerously-load-development-channels server:plane`.

## Tests

```
python3 -m unittest discover -s tools/mcp-bridge
```

Nothing runs them in CI.
