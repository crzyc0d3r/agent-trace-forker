import os
import tempfile

from agent_trace import workspace as ws
from agent_trace.supervisor import Supervisor
from agent_trace.trace_store import ShepherdStore


def _check_positive(workspace_dir: str):
    value = int(ws.read_file(workspace_dir, "value.txt"))
    if value > 0:
        return True, "positive"
    return False, f"value {value} is not positive"


def test_supervisor_reverts_failing_commit():
    with tempfile.TemporaryDirectory() as base:
        workspace_dir = os.path.join(base, "workspace")
        os.makedirs(workspace_dir)
        store = ShepherdStore(os.path.join(base, "trace"))
        supervisor = Supervisor(store, _check_positive)

        ws.write_file(workspace_dir, "value.txt", "5")
        good = store.commit(workspace_dir, "init", "good value")
        assert supervisor.observe(workspace_dir, good) is None

        ws.write_file(workspace_dir, "value.txt", "-1")
        bad = store.commit(workspace_dir, "edit_tool", "breaks invariant")
        message = supervisor.observe(workspace_dir, bad)

        assert message is not None
        assert supervisor.reverts_triggered == 1
        assert ws.read_file(workspace_dir, "value.txt") == "5"
        assert store.head == good.commit_id
