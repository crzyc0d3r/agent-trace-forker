import os
import tempfile

from agent_trace import workspace as ws
from agent_trace.trace_store import ShepherdStore


def test_commit_fork_and_revert_roundtrip():
    with tempfile.TemporaryDirectory() as base:
        workspace_dir = os.path.join(base, "workspace")
        trace_dir = os.path.join(base, "trace")
        os.makedirs(workspace_dir)

        store = ShepherdStore(trace_dir)
        ws.write_file(workspace_dir, "a.txt", "v1")
        c1 = store.commit(workspace_dir, "init", "first")

        ws.write_file(workspace_dir, "a.txt", "v2")
        store.commit(workspace_dir, "edit_tool", "second")

        assert ws.read_file(workspace_dir, "a.txt") == "v2"

        # Fork from c1 into a fresh directory: original workspace untouched.
        forked_dir = os.path.join(base, "forked")
        store.fork(c1.commit_id, forked_dir)
        assert ws.read_file(forked_dir, "a.txt") == "v1"
        assert ws.read_file(workspace_dir, "a.txt") == "v2"

        # Revert the original workspace in place.
        store.revert(c1.commit_id, workspace_dir)
        assert ws.read_file(workspace_dir, "a.txt") == "v1"
        assert store.head == c1.commit_id
        assert len(store.log()) == 1
