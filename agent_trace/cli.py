"""`python -m agent_trace.cli` — runs the scripted demo in a temp directory
and prints the supervisor's auto-revert plus the naive-rewind-vs-shepherd
comparison described in the README.
"""
from __future__ import annotations

import shutil
import tempfile

from .agent_sim import run_demo


def main() -> None:
    base_dir = tempfile.mkdtemp(prefix="agent_trace_demo_")
    try:
        result = run_demo(base_dir)

        print("== Supervisor: live auto-revert ==")
        print(f"Commit {result.supervisor_reverted_on_commit} failed its check:")
        print(f"  {result.supervisor_message}")
        print("  -> reverted to the last known-good commit before anything built on it.")
        print(f"Trace after revert ({len(result.commits_after_supervisor)} commits): "
              + " -> ".join(result.commits_after_supervisor))

        print()
        print("== Full rollback: naive rewind vs. shepherd-style revert ==")
        print(f"{'':28}{'naive rewind':<20}{'shepherd revert'}")
        print(f"{'installed packages left:':28}"
              f"{str(result.naive_rewind_leftover_packages):<20}"
              f"{result.shepherd_revert_packages}")
        print(f"{'tmp_cache/output.txt left:':28}"
              f"{str(result.naive_rewind_leftover_tmp_file_exists):<20}"
              f"{result.shepherd_revert_tmp_file_exists}")
        print()
        print("Naive rewind only undoes what the Edit tool touched (app.py). It has")
        print("no record of the bash-driven package install or file write, so both")
        print("linger after a 'full' rewind. Shepherd's revert restores the entire")
        print("workspace snapshot, so the rollback is actually clean.")
    finally:
        shutil.rmtree(base_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
