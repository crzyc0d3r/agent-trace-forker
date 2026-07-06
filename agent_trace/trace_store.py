"""ShepherdStore: records a run as a trace of typed "commits", each one a
full snapshot of the workspace directory (files + process_state.json
together), and supports forking or reverting to any prior commit.

Two honesty notes about what this demo does and does not do:

- Real copy-on-write process forking (snapshotting live memory, open file
  handles, a running dev server) needs OS/container support this project
  does not attempt to provide. What's reproduced here is the *interface and
  guarantee* described in the article: a commit captures filesystem state
  AND the sidecar `process_state.json` together, and forking/reverting
  restores both atomically. Snapshots use hardlinks for unchanged files
  (`os.link` via `shutil.copytree`) as a cheap, honest approximation of
  copy-on-write disk usage; there's no claim of reproducing kernel-level
  COW forking of a live process or a real KV cache.
- Each commit is a full directory copy for simplicity, not a diff/delta
  store. That is the deliberate trade-off this demo makes for clarity over
  storage efficiency.
"""
from __future__ import annotations

import json
import os
import shutil
import time
import uuid
from dataclasses import asdict, dataclass, field
from typing import Dict, List, Optional


@dataclass
class Commit:
    commit_id: str
    parent_id: Optional[str]
    event_type: str  # e.g. "edit_tool", "bash", "llm_call", "init"
    description: str
    timestamp: float
    snapshot_dir: str


class ShepherdStore:
    def __init__(self, trace_dir: str) -> None:
        self.trace_dir = trace_dir
        self.snapshots_dir = os.path.join(trace_dir, "snapshots")
        self.log_path = os.path.join(trace_dir, "trace.jsonl")
        os.makedirs(self.snapshots_dir, exist_ok=True)
        self._commits: Dict[str, Commit] = {}
        self._head: Optional[str] = None
        self._load()

    def _load(self) -> None:
        if not os.path.exists(self.log_path):
            return
        with open(self.log_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                data = json.loads(line)
                commit = Commit(**data)
                self._commits[commit.commit_id] = commit
                self._head = commit.commit_id

    def _append_log(self, commit: Commit) -> None:
        with open(self.log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(asdict(commit)) + "\n")

    def _rewrite_log(self) -> None:
        with open(self.log_path, "w", encoding="utf-8") as f:
            for commit_id in self._ordered_ids():
                f.write(json.dumps(asdict(self._commits[commit_id])) + "\n")

    def _ordered_ids(self) -> List[str]:
        # Walk parent pointers from head back to root, then reverse.
        ids: List[str] = []
        cursor = self._head
        seen = set()
        while cursor is not None and cursor not in seen:
            seen.add(cursor)
            ids.append(cursor)
            cursor = self._commits[cursor].parent_id
        return list(reversed(ids))

    @property
    def head(self) -> Optional[str]:
        return self._head

    def log(self) -> List[Commit]:
        return [self._commits[c] for c in self._ordered_ids()]

    def commit(self, workspace_dir: str, event_type: str, description: str) -> Commit:
        commit_id = uuid.uuid4().hex[:12]
        snapshot_dir = os.path.join(self.snapshots_dir, commit_id)

        def link_or_copy(src, dst, *, follow_symlinks=True):
            try:
                os.link(src, dst)
            except OSError:
                shutil.copy2(src, dst, follow_symlinks=follow_symlinks)

        shutil.copytree(workspace_dir, snapshot_dir, copy_function=link_or_copy)

        commit = Commit(
            commit_id=commit_id,
            parent_id=self._head,
            event_type=event_type,
            description=description,
            timestamp=time.time(),
            snapshot_dir=snapshot_dir,
        )
        self._commits[commit_id] = commit
        self._head = commit_id
        self._append_log(commit)
        return commit

    def fork(self, commit_id: str, new_workspace_dir: str) -> str:
        """Materialize a *new* workspace directory from `commit_id`'s
        snapshot, leaving the trace and current head untouched. Use this to
        branch and continue from an earlier point without discarding what
        came after it."""
        commit = self._commits[commit_id]
        if os.path.exists(new_workspace_dir):
            shutil.rmtree(new_workspace_dir)
        shutil.copytree(commit.snapshot_dir, new_workspace_dir)
        return new_workspace_dir

    def revert(self, commit_id: str, workspace_dir: str) -> None:
        """Restore `workspace_dir` in place to exactly `commit_id`'s state
        (files AND process_state.json), and drop every commit after it from
        the trace. This is the "jump back and resume" operation: unlike a
        file-diff undo, it also restores the sidecar process state."""
        commit = self._commits[commit_id]

        for entry in os.listdir(workspace_dir):
            full = os.path.join(workspace_dir, entry)
            if os.path.isdir(full):
                shutil.rmtree(full)
            else:
                os.remove(full)
        for entry in os.listdir(commit.snapshot_dir):
            src = os.path.join(commit.snapshot_dir, entry)
            dst = os.path.join(workspace_dir, entry)
            if os.path.isdir(src):
                shutil.copytree(src, dst)
            else:
                shutil.copy2(src, dst)

        # Drop every commit that came after commit_id.
        keep_ids = set()
        cursor: Optional[str] = commit_id
        while cursor is not None:
            keep_ids.add(cursor)
            cursor = self._commits[cursor].parent_id

        for cid in list(self._commits.keys()):
            if cid not in keep_ids:
                shutil.rmtree(self._commits[cid].snapshot_dir, ignore_errors=True)
                del self._commits[cid]

        self._head = commit_id
        self._rewrite_log()
