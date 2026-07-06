"""A small scripted "agent run" used to demonstrate the difference between
a file-diff-only undo (RewindStore) and a full workspace+process-state
trace (ShepherdStore). Every step is tagged as either:

  - edit_tool: goes through both RewindStore (it records the file diff)
    and ShepherdStore (it snapshots the whole workspace).
  - bash: goes through ShepherdStore only, standing in for anything that
    happens outside an instrumented edit tool (installing a package,
    writing a file with a shell command, a dev server dropping files in
    /tmp). RewindStore has no visibility into these at all, mirroring the
    real gap the article describes for Claude Code's `rewind` command.

Nothing here calls a real package manager or a real shell; `run_bash()`
only *simulates* the side effect on process_state.json / the filesystem,
which is all that's needed to demonstrate the revert behavior.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from . import workspace as ws
from .naive_undo import RewindStore
from .supervisor import Supervisor
from .trace_store import Commit, ShepherdStore

APP_PY_V0 = '''def greet(name):
    return f"Hello, {name}!"
'''

APP_PY_V1 = '''def greet(name):
    """Feature added: cheerful punctuation."""
    return f"Hello, {name}!!"
'''

APP_PY_V2_BUGGY = '''def greet(name):
    """Refactor introduces a bug: returns None instead of the greeting."""
    message = f"Hello, {name}!!"
'''


def edit_tool(
    workspace_dir: str,
    rewind: RewindStore,
    relative_path: str,
    new_content: str,
) -> None:
    """Stand-in for Claude Code's Edit tool: writes a file AND records the
    prior content in the naive undo history."""
    previous: Optional[str]
    full_path = os.path.join(workspace_dir, relative_path)
    previous = ws.read_file(workspace_dir, relative_path) if os.path.exists(full_path) else None
    ws.write_file(workspace_dir, relative_path, new_content)
    rewind.record_edit(relative_path, previous)


def bash_install_package(workspace_dir: str, package: str) -> None:
    """Stand-in for `pip install <package>` — invisible to RewindStore."""
    state = ws.read_process_state(workspace_dir)
    if package not in state.installed_packages:
        state.installed_packages.append(package)
    ws.write_process_state(workspace_dir, state)


def bash_write_file(workspace_dir: str, relative_path: str, content: str) -> None:
    """Stand-in for `echo "..." > some/file` — invisible to RewindStore."""
    ws.write_file(workspace_dir, relative_path, content)


def check_app_py(workspace_dir: str) -> Tuple[bool, str]:
    """A tiny stand-in for a test suite: import-free check that `greet()`
    still returns a string containing the name, by executing the file's
    source in an isolated namespace."""
    source = ws.read_file(workspace_dir, "app.py")
    namespace: dict = {}
    try:
        exec(compile(source, "app.py", "exec"), namespace)  # noqa: S102 - controlled demo input
        result = namespace["greet"]("World")
        if isinstance(result, str) and "World" in result:
            return True, "greet('World') returned a valid greeting"
        return False, f"greet('World') returned unexpected value: {result!r}"
    except Exception as exc:  # noqa: BLE001 - want to report any failure as a check failure
        return False, f"app.py raised {exc!r}"


@dataclass
class DemoResult:
    supervisor_reverted_on_commit: str
    supervisor_message: str
    commits_after_supervisor: List[str]
    naive_rewind_leftover_packages: List[str]
    naive_rewind_leftover_tmp_file_exists: bool
    shepherd_revert_packages: List[str]
    shepherd_revert_tmp_file_exists: bool
    shepherd_revert_app_py: str


def run_demo(base_dir: str) -> DemoResult:
    """Runs the full scripted sequence twice from the same recorded trace:
    once showing the supervisor auto-reverting a bad commit in real time,
    and once comparing what a full "undo everything" looks like under the
    naive rewind-style store vs. the full trace store."""
    workspace_dir = os.path.join(base_dir, "workspace")
    trace_dir = os.path.join(base_dir, "trace")
    os.makedirs(workspace_dir, exist_ok=True)

    rewind = RewindStore()
    store = ShepherdStore(trace_dir)
    supervisor = Supervisor(store, check_app_py)

    # Step 0: init.
    ws.write_file(workspace_dir, "app.py", APP_PY_V0)
    ws.write_process_state(workspace_dir, ws.ProcessState())
    commit0 = store.commit(workspace_dir, "init", "initial workspace")

    # Step 1: edit_tool - good change.
    edit_tool(workspace_dir, rewind, "app.py", APP_PY_V1)
    commit1 = store.commit(workspace_dir, "edit_tool", "add cheerful punctuation")

    # Step 2: bash - install a package (invisible to rewind).
    bash_install_package(workspace_dir, "requests")
    commit2 = store.commit(workspace_dir, "bash", "pip install requests")

    # Step 3: bash - write a file directly (invisible to rewind).
    bash_write_file(workspace_dir, "tmp_cache/output.txt", "cached data\n")
    commit3 = store.commit(workspace_dir, "bash", "echo > tmp_cache/output.txt")

    # Step 4: edit_tool - bad change, breaks app.py.
    edit_tool(workspace_dir, rewind, "app.py", APP_PY_V2_BUGGY)
    commit4 = store.commit(workspace_dir, "edit_tool", "refactor greet (introduces bug)")

    # The supervisor watches commit4 and should catch the break immediately,
    # reverting to commit3 (the last known-good state) before anything else
    # builds on top of the bug.
    message = supervisor.observe(workspace_dir, commit4)
    assert message is not None, "expected the supervisor to catch the introduced bug"

    commits_after = [c.commit_id for c in store.log()]

    # --- Now compare a full "undo everything" under both approaches. ---
    # Naive rewind: undo every edit_tool change it knows about. It has no
    # record of the two bash steps at all.
    rewind_workspace = os.path.join(base_dir, "rewind_replay")
    store.fork(commit3.commit_id, rewind_workspace)
    # Re-apply the bad edit + record it, exactly as it happened live, so
    # the naive store has something to rewind from.
    rewind_replay = RewindStore()
    edit_tool(rewind_workspace, rewind_replay, "app.py", APP_PY_V2_BUGGY)
    rewind_replay.rewind_all(rewind_workspace)
    leftover_state = ws.read_process_state(rewind_workspace)
    leftover_tmp_exists = os.path.exists(os.path.join(rewind_workspace, "tmp_cache", "output.txt"))

    # Shepherd: revert the *original* workspace all the way back to commit0.
    shepherd_workspace = os.path.join(base_dir, "shepherd_replay")
    store.fork(commit0.commit_id, shepherd_workspace)
    reverted_state = ws.read_process_state(shepherd_workspace)
    reverted_tmp_exists = os.path.exists(os.path.join(shepherd_workspace, "tmp_cache", "output.txt"))
    reverted_app_py = ws.read_file(shepherd_workspace, "app.py")

    return DemoResult(
        supervisor_reverted_on_commit=commit4.commit_id,
        supervisor_message=message,
        commits_after_supervisor=commits_after,
        naive_rewind_leftover_packages=leftover_state.installed_packages,
        naive_rewind_leftover_tmp_file_exists=leftover_tmp_exists,
        shepherd_revert_packages=reverted_state.installed_packages,
        shepherd_revert_tmp_file_exists=reverted_tmp_exists,
        shepherd_revert_app_py=reverted_app_py,
    )
