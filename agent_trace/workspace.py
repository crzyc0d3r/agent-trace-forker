"""A tiny stand-in for an agent's sandbox: a directory of files plus a bit
of *non-file* runtime state (installed packages, environment variables,
"cache" reuse counter). Real agent runs also carry process memory, open
file handles, and KV cache, none of which live in the filesystem, which is
exactly the state a plain file-diff undo can never restore. This project
represents that extra state as a JSON sidecar file, `process_state.json`,
that lives inside the workspace and gets versioned along with everything
else.
"""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from typing import Dict, List


STATE_FILENAME = "process_state.json"


@dataclass
class ProcessState:
    installed_packages: List[str] = field(default_factory=list)
    env_vars: Dict[str, str] = field(default_factory=dict)
    kv_cache_tokens_reused: int = 0

    def to_json(self) -> str:
        return json.dumps(asdict(self), indent=2, sort_keys=True)

    @classmethod
    def from_json(cls, text: str) -> "ProcessState":
        return cls(**json.loads(text))


def read_process_state(workspace_dir: str) -> ProcessState:
    path = os.path.join(workspace_dir, STATE_FILENAME)
    if not os.path.exists(path):
        return ProcessState()
    with open(path, "r", encoding="utf-8") as f:
        return ProcessState.from_json(f.read())


def write_process_state(workspace_dir: str, state: ProcessState) -> None:
    write_file(workspace_dir, STATE_FILENAME, state.to_json())


def write_file(workspace_dir: str, relative_path: str, content: str) -> None:
    """Write `content` to `relative_path` using write-new-then-rename
    instead of truncating in place.

    This matters because ShepherdStore snapshots unchanged files with
    hardlinks (`os.link`) for cheap copy-on-write-like storage. A hardlink
    shares the same inode/data as the original: truncating and rewriting a
    file *in place* would silently corrupt every earlier snapshot that
    links to it too. Writing to a fresh temp file and calling `os.replace`
    instead always creates a new inode for the new content, so old
    snapshots keep pointing at the untouched original data. This is the
    same trick rsync's `--link-dest` and Time Machine-style backups rely
    on.
    """
    full_path = os.path.join(workspace_dir, relative_path)
    directory = os.path.dirname(full_path) or workspace_dir
    os.makedirs(directory, exist_ok=True)
    tmp_path = os.path.join(directory, f".{os.path.basename(full_path)}.tmp-{os.getpid()}-{id(content)}")
    with open(tmp_path, "w", encoding="utf-8") as f:
        f.write(content)
    os.replace(tmp_path, full_path)


def read_file(workspace_dir: str, relative_path: str) -> str:
    with open(os.path.join(workspace_dir, relative_path), "r", encoding="utf-8") as f:
        return f.read()
