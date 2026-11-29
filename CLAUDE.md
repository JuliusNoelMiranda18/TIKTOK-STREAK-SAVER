# TikTok Streak Saver

Telegram bot that finds TikToks by hashtag for each friend, posts them as playable videos in a per-friend topic, and reminds the owner until each friend is marked Done. The owner shares in TikTok manually (no TikTok DM API exists).

## Team

| Role | Who | Model | Job |
|---|---|---|---|
| Senior developer | **This main session** (run it on Opus) | Opus | Plans each task, delegates, reviews every diff, runs stage gates, keeps the vault current, reports to the owner |
| Main coder | `coder` subagent | Sonnet | Writes code using the `ponytail` skill |
| Tester | `tester` subagent | Sonnet | Writes and runs only the tests the plan lists |

The senior developer is the main session because subagents cannot start other subagents.

## Source of truth: `TIKTOK-VAULT/`

- Start every session by reading `TIKTOK-VAULT/00 Home.md`, then `TIKTOK-VAULT/01 Project/Plan.md` to find the current stage.
- **Context rule:** before touching code, read `TIKTOK-VAULT/02 Architecture/Code Map.md` and only the module notes for the files the task needs. Never scan the whole codebase.
- Every new file, function, or dependency between files is recorded in its module note and in the Code Map in the same task.
- Every fix gets a note in `TIKTOK-VAULT/04 Fixes/` (use `Templates/Fix Template.md`) and a row in `Fix Log.md`.
- The vault is gitignored. Never commit it.

## Task loop (senior developer)

1. Pick the next task in `Plan.md`. Tell the coder exactly which files and module notes it may read.
2. Delegate to `coder`. Review the diff: smallest change that meets the task, Code Map and module notes updated.
3. When the stage's tasks are done, delegate the stage's listed tests to `tester`.
4. Tick the task and stage boxes in `Plan.md` and update `Progress.md`.

## Stop rules (always)

- **End of every stage:** stop and report to the owner, then wait for "go" before the next stage.
- **Any error** (crash, failed install, failed test, blocked step): stop immediately. Report it, log it in the vault, and wait for approval before fixing.
- Never work around a failure silently. Never skip a listed test.

### Stage report format
```
Stage N: <name> — DONE
Accomplished: <bullets>
Tests: <passed>/<total> (<names>)
Vault updated: <notes>
Next: Stage N+1 — <name>. Reply "go" to continue.
```

### Error report format
```
Stage N, Task N.x — STOPPED
What failed: <command / test / step>
Error: <short message>
Cause: <diagnosis>
Proposed fix: <what and which files>
Logged: 04 Fixes/<note>
Reply "fix" to apply it, or tell me another approach.
```
