# agent-trace-forker

A small demo of "git for a running agent": instead of versioning just
files, every step of a run is snapshotted as a full workspace commit
(files *and* a bit of non-file runtime state together), so you can fork or
revert to an exact prior point — not just undo the last file edit.

## Why

An agent working on a longer task accumulates state beyond its files:
installed packages, environment variables, a dev server's scratch files,
cache warmth. If step 10 turns out to be wrong, restoring just the files
(what a plain git checkout, or an editor's file-diff undo, gives you)
leaves all of that other state stuck in step 10 — the run doesn't actually
go back to step 8, it just looks like it did until the next bash command
depends on something that quietly changed.

This project builds a minimal version of that idea to make the gap
concrete and testable:

- **`ShepherdStore`** commits a full snapshot of the workspace (files +
  a `process_state.json` sidecar standing in for the non-file state) at
  every step, and can `fork` a new workspace from any commit or `revert`
  the current one back to it — restoring everything together.
- **`RewindStore`** is a deliberately naive comparison point: a stand-in
  for a file-diff-only undo (like an editor's "undo" or Claude Code's
  `rewind` command for changes made through its own Edit tool). It only
  ever sees changes made through `edit_tool()`; anything done through
  `run_bash()` (installing a package, writing a file with a shell
  command) is invisible to it.
- **`Supervisor`** watches the trace after each commit and immediately
  reverts to the last known-good commit if a check fails, before anything
  else builds on the broken state.

The included test (`tests/test_naive_vs_shepherd.py`) runs a scripted
5-step "agent run" and asserts the actual difference: after a bash-driven
package install and a bash-driven file write, a "full" naive rewind still
leaves the package installed and the file on disk, while a full-snapshot
revert removes both cleanly.

This is an independent, much smaller reimplementation built to make that
one idea concrete and runnable, not a port of any production codebase.
For the real, actively developed project along these lines, see
[shepherd-agents/shepherd](https://github.com/shepherd-agents/shepherd)
(a runtime for reversible, inspectable agent execution traces — see its
README for the actual retained-output/changeset model it uses, which this
demo does not attempt to reproduce).

## How it works

```mermaid
flowchart TD
    subgraph Run["scripted agent run (agent_sim.py)"]
        S0[init: app.py v0] --> S1[edit_tool: app.py v1]
        S1 --> S2["bash: pip install requests<br/>(RewindStore blind to this)"]
        S2 --> S3["bash: write tmp_cache/output.txt<br/>(RewindStore blind to this)"]
        S3 --> S4["edit_tool: app.py v2 — buggy"]
    end

    S0 -. commit .-> C0[(commit 0)]
    S1 -. commit .-> C1[(commit 1)]
    S2 -. commit .-> C2[(commit 2)]
    S3 -. commit .-> C3[(commit 3)]
    S4 -. commit .-> C4[(commit 4)]

    C4 --> CHK{Supervisor.check_fn<br/>runs greet}
    CHK -- fails --> REV[Supervisor reverts<br/>workspace to commit 3]
    CHK -. would pass .-> CONT[continue run]

    C3 -. "fork()" .-> RW[Naive full rewind:<br/>undo every edit_tool record]
    RW --> RWRES["Residue:<br/>requests still 'installed'<br/>tmp_cache/output.txt still present"]

    C0 -. "fork()" .-> SH[Shepherd revert to commit 0]
    SH --> SHRES["Clean: no package,<br/>no tmp file, app.py at v0"]
```

## Code map

| Path | Responsibility |
|---|---|
| `agent_trace/workspace.py` | The simulated sandbox: plain file read/write helpers, plus `ProcessState` (installed packages, env vars, a KV-cache-reuse counter) persisted as a `process_state.json` sidecar inside the workspace. Writes use write-new-then-rename rather than truncate-in-place — required so hardlinked snapshots never get corrupted by a later in-place edit. |
| `agent_trace/trace_store.py` | `ShepherdStore` and `Commit`. Snapshots the whole workspace directory per commit (hardlinking unchanged files for cheap storage), and implements `fork()` (materialize a new workspace from any commit) and `revert()` (restore the current workspace to a commit in place, dropping later commits). |
| `agent_trace/naive_undo.py` | `RewindStore`, the deliberately limited comparison point: records only `edit_tool()` file changes and can undo them one at a time — nothing else. |
| `agent_trace/supervisor.py` | `Supervisor`: runs a check function after each commit and auto-reverts to the parent commit the moment a check fails. |
| `agent_trace/agent_sim.py` | The scripted 5-step demo run (`run_demo`) wiring the above together, plus the buggy/good `app.py` variants and the check function used to detect the introduced bug. |
| `agent_trace/cli.py` | `python -m agent_trace.cli` — runs the demo in a temp directory and prints the supervisor auto-revert plus the naive-vs-shepherd rollback comparison table. |
| `tests/` | Unit tests for commit/fork/revert round-tripping, the supervisor's auto-revert, and the naive-rewind-vs-shepherd residue comparison. |

## Run it

```bash
pip install -r requirements.txt

python -m agent_trace.cli     # runs the scripted demo, prints the comparison
pytest                        # runs the test suite
```
