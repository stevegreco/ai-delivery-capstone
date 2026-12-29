"""The hook that keeps agents from changing the dataset or .env through the shell (W8-08)."""

import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
HOOK = ROOT / ".claude" / "hooks" / "protect_files.py"
spec = importlib.util.spec_from_file_location("protect_files", HOOK)
hook = importlib.util.module_from_spec(spec)
spec.loader.exec_module(hook)

D = hook.DATASET
CSV = f"{D}/data/requirements.csv"


@pytest.fixture
def project(tmp_path):
    """A project folder holding a dataset, so these tests don't need the real one."""
    (tmp_path / D / "data").mkdir(parents=True)
    return tmp_path


@pytest.mark.parametrize("command", [
    f"rm {CSV}",
    f"rm -rf {D}",
    "rm -rf Capstone4_AI*",
    "rm -rf .",
    f"sed -i '' 's/a/b/' {CSV}",
    f"perl -pi -e 's/a/b/' {CSV}",
    f"echo x >> {CSV}",
    f'echo x > "$PWD/{CSV}"',
    f"cat a.csv | tee {CSV}",
    f"cp /tmp/a.csv {CSV}",
    f"mv {CSV} /tmp/",
    f"cd {D}/data && rm requirements.csv",
    f"cd {D} && echo x > new.csv",
    f"D={D}; rm $D/README.md",
    f"for f in {D}/data/*; do sed -i '' s/a/b/ $f; done",
    f"find {D} -name '*.csv' -delete",
    f"find {D} -type f | xargs rm",
    f"git checkout HEAD~3 -- {D}",
    f"bash -c 'rm {CSV}'",
    f'echo "$(rm {CSV})"',
    f"python3 -c \"open('{CSV}', 'w').write('')\"",
    f"uv run python - <<'EOF'\nfrom pathlib import Path\nPath('{CSV}').write_text('')\nEOF",
    f"python3 - <<'EOF'\nfrom pathlib import Path\np = Path('{CSV}')\nt = p.read_text()\np.write_text(t)\nEOF",
    "python3 -c \"open('.env', 'a').write('KEY=1')\"",
    "bash <<'EOF'\nrm .env\nEOF",
    f"unzip a.zip -d {D}",
    "echo KEY=1 >> .env",
    "echo KEY=1 >> ../../../.env",
    "cp .env.example .env",
    "rm .env",
    "ls\nrm .env",
    "git clean -fdx",
    # Found in review of PR #62
    "rm -rf ..",
    f"rsync -a /tmp/x {D}/ --exclude=*.tmp",
    f"rsync -at /tmp/x {D}/ --exclude '*.tmp'",
    "cp /tmp/a .env --backup=simple",
    f"cp --target-directory={D}/data /tmp/a.csv",
    f"cp -t {D}/data /tmp/a.csv",
    "curl https://example.com --output=.env",
    "curl -fsSLo .env https://example.com",
    f"tar -C {D} -xf /tmp/a.tar",
    f"tar -v -x -f /tmp/a.tar -C {D}",
    f"tar xzf /tmp/a.tgz -C {D}",
    f"tar -czf {D}/a.tgz src",
    "git checkout HEAD -- .",
    "git restore .",
    "git rm -rf .",
    "git commit -m \"$(cat <<'EOF'\nmsg\nEOF\n)\" && python3 - <<'PY'\nopen('.env', 'w').write('x')\nPY",
    "echo \"$(python3 - <<'PY'\nopen('.env', 'w').write('x')\nPY\n)\"",
    f"(cd /tmp && ls) && cd {D} && rm README.md",
    f"cd {D} && cd /tmp && cd - && rm README.md",
    f"find {D} -type f |\n  xargs rm",
])
def test_a_command_that_changes_a_protected_file_is_refused(command, project):
    assert hook.is_blocked(command.replace("$PWD", str(project)), str(project))


@pytest.mark.parametrize("command", [
    "ls",
    f"cat {CSV}",
    f"head -5 {CSV} > /tmp/sample.csv",
    f"grep '>' {CSV}",
    f"cp {CSV} /tmp/",
    f"sed -n 1,5p {CSV}",
    f"find {D} -name '*.csv'",
    f"wc -l {D}/data/*.csv 2>/dev/null | sort -n",
    f"python3 -c \"print(open('{CSV}').read())\"",
    "python3 - <<'EOF'\nfrom dotenv import load_dotenv; load_dotenv('.env')\nopen('/tmp/x', 'w').write('')\nEOF",
    "python3 - <<'EOF'\np = 'docs/a.md'\ns = open(p).read() + 'never edit .env'\nopen(p, 'w').write(s)\nEOF",
    f"python3 - <<'EOF'\nrows = open('{CSV}').read()\nout = open('/tmp/x', 'w')\nEOF",
    f"git log --oneline -- {D}",
    f"git diff --stat {D} 2>&1",
    "cp .env.example /tmp/x && rm /tmp/x",
    "echo NEW= >> .env.example",
    "grep -c LLM_MODEL .env",
    "find . -name __pycache__ -exec rm -rf {} +",
    "rm -rf .pytest_cache",
    "git checkout main",
    "git clean -fd",
    "git commit -m 'Refuse rm .env and > .env'",
    f"git commit -m \"$(cat <<'EOF'\nDon't rm {CSV}\nrm .env\nEOF\n)\"",
    "cat > notes.md <<'EOF'\nrm .env\nEOF",
    "# rm .env\nls",
    # Found in review of PR #62
    f"python3 - <<'EOF'\nrows = open('{CSV}').read()\nopen('/tmp/x', 'w').write(rows)\nEOF",
    f"(cd {D} && ls) && rm scratch.txt",
    f"cd {D} && cd && rm scratch.txt",
    "grep -c LLM_MODEL .env && find /tmp/x -name '*.tmp' | xargs rm",
    f"rsync -at {D}/ /tmp/copy",
    f"tar -czf /tmp/a.tgz {D}",
    f"tar -tf {D}/a.tgz",
    "git restore --staged .",
    "git checkout -b new-branch",
    "uv run rebuild-db",
    "uv run pytest",
])
def test_reading_and_unrelated_work_is_allowed(command, project):
    assert not hook.is_blocked(command, str(project))


def run(command):
    call = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": str(ROOT)}
    return subprocess.run([sys.executable, HOOK], input=json.dumps(call), capture_output=True,
                          text=True, check=True).stdout


def test_the_answer_is_one_claude_code_understands():
    answer = json.loads(run("rm .env"))["hookSpecificOutput"]
    assert (answer["hookEventName"], answer["permissionDecision"]) == ("PreToolUse", "deny")
    assert "ask the user" in answer["permissionDecisionReason"]
    assert run("ls") == ""


def test_the_settings_run_the_hook_and_deny_edits():
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text())
    [entry] = settings["hooks"]["PreToolUse"]
    assert entry["matcher"] == "Bash"
    assert HOOK.name in entry["hooks"][0]["command"]
    assert settings["permissions"]["deny"] == [f"Edit(//**/{D}/**)", "Edit(//**/.env)"]
