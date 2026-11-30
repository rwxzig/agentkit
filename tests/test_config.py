"""The project-facts layer: `agentkit.toml`, the version pin, the layers, and the commands that read them.

    python -m pytest tests -q
"""
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import agentkit  # noqa: E402
from agentkit import config, edit, gates, record, testcmd  # noqa: E402
from agentkit.cli import main  # noqa: E402
from agentkit.textfile import scratch_dir  # noqa: E402


@pytest.fixture
def repo(tmp_path):
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    return tmp_path


def write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_without_a_config_the_defaults_apply(repo):
    settings = config.load(repo)
    assert (settings.scratch, settings.read_only, settings.runner, settings.records) == (
        "target/scratch", (), "cargo", None)
    assert scratch_dir("x", repo) == repo / "target" / "scratch" / "x"


def test_every_setting_is_read_and_a_typo_is_refused(repo):
    settings = config.parse(
        '[agentkit]\nversion = "9.9.9"\nscratch = "build/agent"\nread_only = ["vendor"]\n'
        'layers = ["tools:mylayer"]\n[test]\nrunner = "pytest"\n[records]\ndone = "CHANGES.md"\n'
        'gate = ["python", "check.py"]\n[memory]\nmirror = "notes"\n[gates]\nfile = "g.toml"\n'
        '[probe]\ntrace_env = "MY_TRACE"\n', repo)
    assert settings.version == "9.9.9" and settings.scratch == "build/agent" and settings.read_only == ("vendor",)
    assert settings.layers == ("tools:mylayer",) and settings.runner == "pytest"
    assert settings.records == config.Records(done="CHANGES.md", gate=["python", "check.py"])
    assert (settings.memory_mirror, settings.gates_file, settings.trace_env) == ("notes", "g.toml", "MY_TRACE")
    for bad, message in [('[agentkit]\nscrach = "x"\n', "unknown \\[agentkit\\]"), ('[tests]\n', "unknown section"),
                         ('[test]\nrunner = "jest"\n', "not one of"), ('[records]\ngate = ["x"]\n', "needs done"),
                         ('[gates]\nfile = "a"\n[gates.set.s]\ngates = []\n', "not both")]:
        with pytest.raises(SystemExit, match=message):
            config.parse(bad, repo)


def test_a_pinned_version_other_than_the_installed_one_refuses_to_run(repo):
    config.check_version(config.parse(f'[agentkit]\nversion = "{agentkit.__version__}"\n', repo), agentkit.__version__)
    with pytest.raises(SystemExit, match="pins agentkit 0.0.1"):
        config.check_version(config.parse('[agentkit]\nversion = "0.0.1"\n', repo), agentkit.__version__)


def test_the_version_is_one_value_in_the_package_and_its_metadata():
    project = tomllib.loads((Path(__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8"))
    assert project["project"]["version"] == agentkit.__version__


def test_scratch_and_read_only_folders_come_from_the_config(repo):
    write(repo / "agentkit.toml", '[agentkit]\nscratch = "out/agent"\nread_only = ["third_party/clones"]\n')
    assert scratch_dir("r", repo) == repo / "out" / "agent" / "r"
    write(repo / "third_party" / "clones" / "x.txt", "a\n")
    write(repo / "third_party" / "mine.txt", "a\n")
    edit.run(write(repo / "ok.toml", '[[edit]]\npath = "third_party/mine.txt"\nold = "a"\nnew = "b"\n'), root=repo)
    assert (repo / "third_party" / "mine.txt").read_text(encoding="utf-8") == "b\n", "outside the folder: written"
    with pytest.raises(SystemExit, match="read-only"):
        edit.run(write(repo / "no.toml", '[[edit]]\npath = "third_party/clones/x.txt"\nold = "a"\nnew = "b"\n'),
                 root=repo)
    write(repo / "inspiration" / "y.txt", "a\n")
    edit.run(write(repo / "free.toml", '[[edit]]\npath = "inspiration/y.txt"\nold = "a"\nnew = "b"\n'), root=repo)
    assert (repo / "inspiration" / "y.txt").read_text(encoding="utf-8") == "b\n", "read-only only where configured"


def test_record_is_refused_in_a_project_that_keeps_no_records(repo):
    write(repo / "DONE.md", "## 1. 2026-11\n")
    spec = write(repo / "r.toml", 'month = "2026-11"\ndone = "- e\\n"\n')
    with pytest.raises(SystemExit, match="keeps no records"):
        record.run(spec, root=repo)
    assert (repo / "DONE.md").read_text(encoding="utf-8") == "## 1. 2026-11\n", "nothing written"


def test_record_writes_to_the_configured_file_and_runs_its_gate(repo):
    write(repo / "agentkit.toml", '[records]\ndone = "docs/CHANGES.md"\ngate = ["python", "gate.py"]\n')
    write(repo / "docs" / "CHANGES.md", "## 1. 2026-12\n")
    write(repo / "gate.py", "print('gate ran')\n")
    record.run(write(repo / "r.toml", 'month = "2026-12"\ndone = "- shipped\\n"\n'), root=repo)
    assert (repo / "docs" / "CHANGES.md").read_text(encoding="utf-8") == "## 1. 2026-12\n- shipped\n"


PYTEST_LOG = """\
..F.E                                                                    [100%]
=========================== short test summary info ============================
FAILED tests/test_a.py::test_two - assert 1 == 2
ERROR tests/test_b.py::test_setup - FileNotFoundError
==================== 1 failed, 3 passed, 1 error in 0.12s =====================
"""


def test_the_pytest_runner_builds_its_command_and_reads_its_failures(repo):
    assert testcmd.command_for("pytest", "tests", "two", False, None) == [
        sys.executable, "-m", "pytest", "tests", "-q", "-k", "two"]
    with pytest.raises(SystemExit, match="cargo's"):
        testcmd.command_for("pytest", "tests", None, True, None)
    assert testcmd.summarize_pytest(PYTEST_LOG) == [
        "FAILED tests/test_a.py::test_two - assert 1 == 2", "ERROR tests/test_b.py::test_setup - FileNotFoundError",
        "1 failed, 3 passed, 1 error in 0.12s"]


def test_the_test_command_runs_the_configured_runner(repo, capsys):
    write(repo / "agentkit.toml", '[test]\nrunner = "pytest"\n')
    write(repo / "tests" / "test_x.py", "def test_ok():\n    assert True\n\ndef test_bad():\n    assert 1 == 2\n")
    assert testcmd.run("tests", None, False, None, root=repo) != 0
    out = capsys.readouterr().out
    assert "FAILED tests/test_x.py::test_bad" in out and "1 failed, 1 passed" in out
    assert (repo / "target" / "scratch" / "test-tests" / "test.log").exists()


def test_gate_sets_may_live_in_the_config_itself(repo, capsys):
    write(repo / "agentkit.toml", f'[gates.set.done]\ngates = [\n  {{ name = "ok", run = [{sys.executable!r}, "-c", '
          f'"print(1)"] }},\n]\n')
    assert gates.run("done", root=repo) == 0
    assert "PASS  ok" in capsys.readouterr().out
    with pytest.raises(SystemExit, match="no set 'other'"):
        gates.run("other", root=repo)


def test_the_probe_hands_its_run_folder_to_the_code_in_the_configured_variable(repo):
    from agentkit import probe

    write(repo / "agentkit.toml", '[probe]\ntrace_env = "MY_TRACE"\n')
    write(repo / "code.txt", "x\n")
    write(repo / "show.py", "import os, pathlib\npathlib.Path(os.environ['MY_TRACE'], 'seen.txt').write_text('ok')\n"
                            "print('P,1')\n")
    spec = write(repo / "p.toml", f'run = "p"\ntest = [{sys.executable!r}, "show.py"]\n'
                 '[[probe]]\npath = "code.txt"\nold = "x"\nnew = "y"\n'
                 '[[collect]]\nprefix = "P,"\ncolumns = "n"\nout = "p.csv"\n')
    assert probe.run(spec, root=repo) == 0
    assert (repo / "target" / "scratch" / "p" / "seen.txt").read_text(encoding="utf-8") == "ok"


LAYER = '''\
def register(commands):
    hello = commands.add_parser("hello", help="a project's own command")
    hello.add_argument("name")
    return {"hello": lambda args: print(f"hello {args.name}") or 7}
'''


def test_a_layer_adds_its_commands_to_the_same_command_line(repo, monkeypatch, capsys):
    write(repo / "tools" / "mylayer_pkg" / "__init__.py", "")
    write(repo / "tools" / "mylayer_pkg" / "commands.py", LAYER)
    write(repo / "agentkit.toml", '[agentkit]\nlayers = ["tools:mylayer_pkg.commands"]\n')
    monkeypatch.chdir(repo)
    assert main(["hello", "world"], prog="proj") == 7
    assert "hello world" in capsys.readouterr().out


def test_a_layer_may_not_take_a_core_commands_name(repo, monkeypatch):
    write(repo / "tools" / "clash_pkg" / "__init__.py", "")
    write(repo / "tools" / "clash_pkg" / "commands.py",
          "def register(commands):\n    commands.add_parser('edit2')\n    return {'edit': lambda a: 0}\n")
    write(repo / "agentkit.toml", '[agentkit]\nlayers = ["tools:clash_pkg.commands"]\n')
    monkeypatch.chdir(repo)
    with pytest.raises(SystemExit, match="already taken"):
        main(["log", "x"])
