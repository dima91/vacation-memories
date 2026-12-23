"""The tests job of the CI workflow runs scripts/test-all.sh; the container tests stay a job of their own."""
from ci_workflow import ROOT, job_block, run_scripts


def test_the_tests_job_runs_every_test_but_the_container_ones_through_test_all():
    scripts = "\n".join(run_scripts(job_block("tests")))
    assert "scripts/test-all.sh --skip-docker" in scripts
    assert "--with-ollama" not in scripts, "the model is not in the runner"
    assert (ROOT / "scripts" / "test-all.sh").stat().st_mode & 0o111, "the script must be executable"


def test_the_container_tests_keep_their_own_job_for_pull_requests_and_tags():
    block = job_block("container-tests")
    assert "scripts/test-docker.sh" in "\n".join(run_scripts(block))
    assert "startsWith(github.ref, 'refs/tags/v') || github.event_name == 'pull_request'" in block
