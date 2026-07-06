"""RewindStore: a minimal stand-in for Claude Code's `rewind` command.

It only ever sees changes made through `edit_file()` (its one instrumented
entry point, standing in for the Edit tool). Anything that happens through
`run_bash()` — installing a package, writing a file with a shell command,
moving a directory — is invisible to it, exactly as the article's
rewind-vs-Shepherd comparison describes. That's the point of this class:
it demonstrates the gap, it isn't trying to be a good undo system.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass
class EditRecord:
    relative_path: str
    previous_content: Optional[str]  # None means the file didn't exist before


class RewindStore:
    def __init__(self) -> None:
        self._history: List[EditRecord] = []

    def record_edit(self, relative_path: str, previous_content: Optional[str]) -> None:
        self._history.append(EditRecord(relative_path, previous_content))

    def rewind_one(self, workspace) -> Optional[EditRecord]:
        """Undo the most recent edit-tool change only. Returns the record
        undone, or None if there is nothing left to rewind."""
        if not self._history:
            return None
        record = self._history.pop()
        import os

        full_path = os.path.join(workspace, record.relative_path)
        if record.previous_content is None:
            if os.path.exists(full_path):
                os.remove(full_path)
        else:
            with open(full_path, "w", encoding="utf-8") as f:
                f.write(record.previous_content)
        return record

    def rewind_all(self, workspace) -> int:
        count = 0
        while self.rewind_one(workspace) is not None:
            count += 1
        return count
