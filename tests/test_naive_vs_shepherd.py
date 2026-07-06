from agent_trace.agent_sim import run_demo


def test_shepherd_revert_is_clean_but_naive_rewind_leaves_residue(tmp_path):
    result = run_demo(str(tmp_path))

    # The supervisor should have caught the introduced bug immediately.
    assert "raised" in result.supervisor_message or "unexpected" in result.supervisor_message

    # Naive rewind never saw the bash-driven changes, so they linger.
    assert result.naive_rewind_leftover_packages == ["requests"]
    assert result.naive_rewind_leftover_tmp_file_exists is True

    # Shepherd's revert restores the full snapshot, including that neither
    # of those bash-driven changes existed yet at commit0.
    assert result.shepherd_revert_packages == []
    assert result.shepherd_revert_tmp_file_exists is False
    assert "greet" in result.shepherd_revert_app_py
