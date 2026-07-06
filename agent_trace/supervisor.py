"""A minimal rule-based "meta-agent" that watches the trace and reverts as
soon as a commit looks wrong, before anything builds on top of it. The
article's version watches a live coding-agent trajectory and reverts on a
failing test; this demo's `check_fn` plays the same role but is a plain
Python callable so the behavior is easy to follow and to unit test.
"""
from __future__ import annotations

from typing import Callable, Optional, Tuple

from .trace_store import Commit, ShepherdStore

CheckFn = Callable[[str], Tuple[bool, str]]  # workspace_dir -> (passed, message)


class Supervisor:
    def __init__(self, store: ShepherdStore, check_fn: CheckFn) -> None:
        self.store = store
        self.check_fn = check_fn
        self.reverts_triggered = 0

    def observe(self, workspace_dir: str, commit: Commit) -> Optional[str]:
        """Call right after a new commit. If `check_fn` fails on the
        resulting workspace, revert to the commit's parent (the last
        known-good state) and return the message explaining why. Returns
        None if the commit passed."""
        passed, message = self.check_fn(workspace_dir)
        if passed:
            return None

        self.reverts_triggered += 1
        parent_id = commit.parent_id
        if parent_id is None:
            raise RuntimeError(
                f"Commit {commit.commit_id} failed check ({message}) and has no "
                "parent to revert to."
            )
        self.store.revert(parent_id, workspace_dir)
        return message
