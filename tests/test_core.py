"""The core's own tests: it edits source, so each command is held to what it promises.

    python -m pytest tests -q
"""
import os
import subprocess
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agentkit import fmt  # noqa: E402
from agentkit import commit, edit, gates, logcmd, logocmd, memory, mutant, new, plot, probe, record, rename, table, tablecmd, testcmd  # noqa: E402
from agentkit.textfile import Snapshot, TextFile  # noqa: E402

# The project facts these tests assume, as a project states them: a read-only `inspiration/` (KRIA's upstream
# clones) and a record file. Each test that needs another fact writes its own config.
FIXTURE_CONFIG = '[agentkit]\nread_only = ["inspiration"]\n\n[records]\ndone = "DONE.md"\n'


@pytest.fixture
def repo(tmp_path):
    """A throwaway git work tree (the commands find their root with git), with a read-only `inspiration/` folder."""
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    (tmp_path / "inspiration").mkdir()
    (tmp_path / "agentkit.toml").write_text(FIXTURE_CONFIG, encoding="utf-8")
    return tmp_path


def spec(path: Path, text: str) -> Path:
    path.write_text(text, encoding="utf-8")
    return path


def test_edit_keeps_each_files_line_endings_and_backslashes(repo):
    crlf = repo / "a.rs"
    crlf.write_bytes(b"fn a() {\r\n    let s = \"x\\n\";\r\n}\r\n")
    lf = repo / "b.rs"
    lf.write_bytes(b"one\ntwo\n")
    edit.run(spec(repo / "e.toml", """
[[edit]]
path = "a.rs"
old = '''    let s = "x\\n";
'''
new = '''    let s = "y\\n";
    let t = 1;
'''
[[edit]]
path = "b.rs"
old = "two"
new = "three"
"""), root=repo)
    assert crlf.read_bytes() == b"fn a() {\r\n    let s = \"y\\n\";\r\n    let t = 1;\r\n}\r\n"
    assert lf.read_bytes() == b"one\nthree\n"


def test_edit_refuses_the_whole_spec_on_a_wrong_count(repo):
    target = repo / "a.rs"
    target.write_text("x x\n", encoding="utf-8")
    other = repo / "b.rs"
    other.write_text("y\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="occurs 2 times"):
        edit.run(spec(repo / "e.toml", """
[[edit]]
path = "b.rs"
old = "y"
new = "z"
[[edit]]
path = "a.rs"
old = "x"
new = "w"
"""), root=repo)
    assert other.read_text(encoding="utf-8") == "y\n", "nothing written when any edit is refused"
    edit.run(spec(repo / "e2.toml", '[[edit]]\npath = "a.rs"\nold = "x"\nnew = "w"\ncount = 2\n'), root=repo)
    assert target.read_text(encoding="utf-8") == "w w\n"


def test_edit_applies_edits_to_one_file_in_order_and_dry_run_writes_nothing(repo):
    target = repo / "a.rs"
    target.write_text("a\n", encoding="utf-8")
    two = spec(repo / "e.toml", '[[edit]]\npath = "a.rs"\nold = "a"\nnew = "b"\n[[edit]]\npath = "a.rs"\nold = "b"\nnew = "c"\n')
    edit.run(two, dry_run=True, root=repo)
    assert target.read_text(encoding="utf-8") == "a\n"
    edit.run(two, root=repo)
    assert target.read_text(encoding="utf-8") == "c\n"


def test_edit_writes_the_update_log_the_repository_tracks_under_inspiration(repo):
    log = repo / "inspiration" / "UPDATE-LOG.md"
    log.write_text("| clone | (review notes) |\n", encoding="utf-8")
    subprocess.run(["git", "add", "inspiration/UPDATE-LOG.md"], cwd=repo, check=True)
    edit.run(spec(repo / "e.toml", '[[edit]]\npath = "inspiration/UPDATE-LOG.md"\nold = "(review notes)"\nnew = "read"\n'), root=repo)
    assert log.read_text(encoding="utf-8") == "| clone | read |\n"


def test_edit_never_writes_under_inspiration(repo):
    upstream = repo / "inspiration" / "x.c"
    upstream.write_text("a\n", encoding="utf-8")
    with pytest.raises(SystemExit, match="read-only"):
        edit.run(spec(repo / "e.toml", '[[edit]]\npath = "inspiration/x.c"\nold = "a"\nnew = "b"\n'), root=repo)
    assert upstream.read_text(encoding="utf-8") == "a\n"


def test_a_snapshot_restores_bytes_and_touches_the_file_past_the_change(tmp_path):
    target = tmp_path / "a.rs"
    target.write_bytes(b"a\r\n")
    os.utime(target, ns=(1_000_000_000, 2_000_000_000))
    snap = Snapshot.take(target)
    TextFile(path=target, text="b\n", crlf=True).write()
    changed_ns = target.stat().st_mtime_ns
    snap.restore()
    assert target.read_bytes() == b"a\r\n"
    assert target.stat().st_mtime_ns >= changed_ns, "newer than the change: a build of it is stale"


def checker(repo: Path) -> list[str]:
    """A test command that fails when the file says `bad` (a stand-in for cargo test)."""
    script = repo / "check.py"
    script.write_text(
        "import sys\n"
        "text = open('lib.rs', encoding='utf-8').read()\n"
        "if 'bad' in text:\n"
        "    print('test tests::guards_it ... FAILED')\n"
        "    sys.exit(101)\n"
        "print('test tests::guards_it ... ok')\n",
        encoding="utf-8",
    )
    return [sys.executable, str(script)]


def test_mutants_are_killed_survive_or_are_invalid_and_the_file_is_restored(repo):
    source = repo / "lib.rs"
    source.write_bytes(b"let good = 1;\r\nlet other = 2;\r\n")
    os.utime(source, ns=(1_000_000_000, 3_000_000_000))
    command = ", ".join(f"'{part}'" for part in checker(repo))
    outcomes = mutant.run(spec(repo / "m.toml", f"""
[defaults]
test = [{command}]
[[mutant]]
name = "caught"
path = "lib.rs"
old = "let good = 1;"
new = "let bad = 1;"
[[mutant]]
name = "uncaught"
path = "lib.rs"
old = "let other = 2;"
new = "let other = 3;"
[[mutant]]
name = "injects nothing"
path = "lib.rs"
old = "not in the file"
new = "x"
"""), root=repo)
    assert [o.verdict for o in outcomes] == ["KILLED", "SURVIVED", "INVALID"]
    assert outcomes[0].failed_tests == ["tests::guards_it"]
    assert source.read_bytes() == b"let good = 1;\r\nlet other = 2;\r\n"
    assert source.stat().st_mtime_ns > 3_000_000_000, "touched: the next build compiles the restored source"


def test_a_mutant_is_graded_by_a_unittest_suite(repo):
    (repo / "lib.py").write_text("GOOD = 1\nOTHER = 2\n", encoding="utf-8")
    (repo / "test_lib.py").write_text("import unittest, lib\nclass T(unittest.TestCase):\n"
                                      "    def test_good(self):\n        self.assertEqual(lib.GOOD, 1)\n", encoding="utf-8")
    command = ", ".join(f"'{part}'" for part in [sys.executable, "-B", "-m", "unittest", "test_lib"])
    outcomes = mutant.run(spec(repo / "m.toml", f"""
[defaults]
test = [{command}]
[[mutant]]
name = "fails"
path = "lib.py"
old = "GOOD = 1"
new = "GOOD = 10"
[[mutant]]
name = "raises"
path = "lib.py"
old = "GOOD = 1"
new = "GOAD = 1"
[[mutant]]
name = "does not import"
path = "lib.py"
old = "GOOD = 1"
new = "GOOD ="
[[mutant]]
name = "uncaught"
path = "lib.py"
old = "OTHER = 2"
new = "OTHER = 3"
"""), root=repo)
    assert [o.verdict for o in outcomes] == ["KILLED", "KILLED", "BROKEN", "SURVIVED"]
    assert outcomes[0].failed_tests == ["test_good"]


def test_a_mutant_whose_test_command_runs_no_test_is_broken_not_killed(repo):
    source = repo / "lib.rs"
    source.write_text("let good = 1;\n", encoding="utf-8")
    script = repo / "build_fails.py"
    script.write_text(
        "import sys\n"
        "if 'bad' in open('lib.rs', encoding='utf-8').read():\n"
        "    print('error: linking with `link.exe` failed')\n"
        "    sys.exit(101)\n"
        "print('test tests::guards_it ... ok')\n",
        encoding="utf-8",
    )
    command = f"'{sys.executable}', '{script}'"
    outcomes = mutant.run(spec(repo / "m.toml", f"""
[defaults]
test = [{command}]
[[mutant]]
name = "the build fails"
path = "lib.rs"
old = "let good = 1;"
new = "let bad = 1;"
"""), root=repo)
    assert [o.verdict for o in outcomes] == ["BROKEN"], "a build failure proves nothing about the tests"
    assert source.read_text(encoding="utf-8") == "let good = 1;\n", "restored"


def test_a_test_that_fails_unmutated_kills_nothing(repo):
    source = repo / "lib.rs"
    source.write_text("let good = 1;\n", encoding="utf-8")
    script = repo / "always_fails.py"
    script.write_text("import sys\nprint('test tests::wrong ... FAILED')\nsys.exit(101)\n", encoding="utf-8")
    command = f"'{sys.executable}', '{script}'"
    outcomes = mutant.run(spec(repo / "m.toml", f"""
[defaults]
test = [{command}]
[[mutant]]
name = "one"
path = "lib.rs"
old = "let good = 1;"
new = "let bad = 1;"
[[mutant]]
name = "two"
path = "lib.rs"
old = "good"
new = "worse"
"""), root=repo)
    assert [o.verdict for o in outcomes] == ["BASELINE", "BASELINE"], "a failing baseline proves nothing"
    assert source.read_text(encoding="utf-8") == "let good = 1;\n", "never mutated"


def test_a_successful_empty_cargo_filter_is_broken_not_survived(repo, monkeypatch):
    source = repo / "lib.rs"
    source.write_text("let good = 1;\n", encoding="utf-8")
    output = "running 0 tests\n\ntest result: ok. 0 passed; 0 failed; 80 filtered out\n"
    monkeypatch.setattr(mutant.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 0, output, ""))
    outcome = mutant.run_one(mutant.Mutant("empty filter", "lib.rs", "good", "bad", ["cargo"]), repo, repo, 1)
    assert outcome.verdict == "BROKEN"
    assert source.read_text(encoding="utf-8") == "let good = 1;\n"


def trace_csv(tmp_path: Path) -> Path:
    """A small trace with numeric, integer, text and empty cells; no column name is special to the toolkit."""
    trace = tmp_path / "flight.csv"
    rows = ["stamp_us,a,b,phase,label,cx,cy,r"]
    for i in range(40):
        phase = 0 if i < 20 else 1
        rows.append(f"{i * 500000},{i},{2 * i},{phase},{'up' if i < 30 else 'level'},"
                    f"{'' if phase == 0 else 0},{'' if phase == 0 else 0},{'' if phase == 0 else 40}")
    trace.write_text("\n".join(rows) + "\n", encoding="utf-8")
    return trace


def test_a_source_infers_or_takes_types_and_scales_derives_and_filters(tmp_path):
    trace = trace_csv(tmp_path)
    data = table.load({
        "path": str(trace),
        "types": {"phase": "int"},
        "scale": {"stamp_us": 1e-6},
        "offset": {"stamp_us": -1.0},
        "derive": {"sum": "a + b", "dist": "hypot(a, b)"},
        "filter": "phase == 1 and label != 'level'",
    }, "t")
    assert data.types["phase"] == "int" and data.types["label"] == "str" and data.types["a"] == "float"
    assert [row["phase"] for row in data.rows] == [1] * 10, "the filter keeps phase 1 while 'up'"
    first = data.rows[0]
    assert first["stamp_us"] == pytest.approx(20 * 0.5 - 1.0), "scaled to seconds, then offset"
    assert first["sum"] == 60.0 and first["dist"] == pytest.approx((20 ** 2 + 40 ** 2) ** 0.5)
    assert [key for key, _ in data.groups("label")] == ["up"]
    with pytest.raises(SystemExit, match="no column 'missing'"):
        data.column("missing")
    with pytest.raises(NameError):
        table.load({"path": str(trace), "derive": {"x": "__import__('os')"}}, "t")


def test_a_spec_draws_any_columns_with_its_own_labels_groups_circles_and_expectations(tmp_path):
    trace = trace_csv(tmp_path)
    spec = tmp_path / "view.toml"
    spec.write_text(f"""
title = "anything"
columns = 2
[source.run]
path = '{trace.as_posix()}'
types = {{ phase = "int" }}
scale = {{ stamp_us = 1e-6 }}
[[panel]]
title = "a over b"
aspect = "equal"
  [[panel.series]]
  x = "b"
  y = "a"
  style = "scatter"
  group = "phase"
  label = "phase {{value}}"
  [[panel.circle]]
  group = "phase"
  centre = ["cx", "cy"]
  radius = "r"
  label = "expected"
[[panel]]
x_label = "s"
  [[panel.series]]
  x = "stamp_us"
  y = "a"
  style = "step"
  label = "a"
  [[panel.hline]]
  y = 30.0
  label = "limit"
  [[panel.band]]
  x = "stamp_us"
  column = "label"
""", encoding="utf-8")
    out = plot.from_spec(spec)
    assert out == spec.with_suffix(".png") and out.stat().st_size > 0
    moved = tmp_path / "other.csv"
    moved.write_bytes(trace.read_bytes())
    assert plot.from_spec(spec, tmp_path / "o.png", {"run": str(moved)}).exists()
    with pytest.raises(SystemExit, match="no source 'nope'"):
        plot.from_spec(spec, tmp_path / "x.png", {"nope": str(moved)})


def test_quick_plots_columns_from_the_command_line_and_changes_lists_transitions(tmp_path, capsys):
    trace = trace_csv(tmp_path)
    out = plot.quick(trace, "stamp_us", ["a", "b"], group="phase", title="t", hlines=[(10.0, "ten")],
                     types={"phase": "int"}, out=tmp_path / "q.png")
    assert out.exists()
    picked = tablecmd.changes(trace, "label", ["stamp_us", "a"])
    assert [(row["label"], row["a"]) for row in picked] == [("up", 0.0), ("level", 30.0)]
    (stats,) = tablecmd.describe(trace, ["a"])
    assert (stats["rows"], stats["min"], stats["max"], stats["max_step"]) == (40, 0.0, 39.0, 1.0)
    (late,) = tablecmd.describe(trace, ["a"], where="a >= 30")
    assert (late["rows"], late["min"]) == (10, 30.0), "the filter keeps one phase"
    assert (late["first"], late["last"]) == (30.0, 39.0), "first and last: a phase's displacement"
    (twice,) = tablecmd.describe(trace, ["d"], where="d >= 60", derive={"d": "2 * a"})
    assert (twice["rows"], twice["first"], twice["max"]) == (10, 60.0, 78.0), "derived before the filter"
    with pytest.raises(SystemExit, match="no file"):
        tablecmd.describe(tmp_path / "missing.csv")
    assert "label" in capsys.readouterr().out


def test_edit_applies_to_another_repository_given_as_its_root(repo, tmp_path):
    other = tmp_path / "upstream"
    other.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=other, check=True)
    (other / "x.cpp").write_text("int a = 1;\n", encoding="utf-8")
    spec_file = spec(repo / "e.toml", '[[edit]]\npath = "x.cpp"\nold = "a = 1"\nnew = "a = 2"\n')
    edit.run(spec_file, root=other)
    assert (other / "x.cpp").read_text(encoding="utf-8") == "int a = 2;\n"
    with pytest.raises(SystemExit, match="outside the repository"):
        edit.run(spec(repo / "f.toml", '[[edit]]\npath = "../escape.cpp"\nold = "a"\nnew = "b"\n'), root=other)


def test_new_writes_files_and_registers_them_keeping_the_target_line_endings(repo):
    lib = repo / "lib.rs"
    lib.write_bytes(b"mod a;\r\npub mod theme;\r\npub use a::a;\r\n")
    template = spec(repo / "t.toml", r"""
[defaults]
kind = "thing"

[[file]]
path = "src/@@name@@/mod.rs"
content = '''//! @@kind@@ @@name@@ with {braces} and \ backslash'''

[[insert]]
path = "lib.rs"
before = "pub mod theme;"
text = "mod @@name@@;"

[[insert]]
path = "lib.rs"
after = "pub use a::a;"
text = "pub use @@name@@::@@name@@;"
""")
    new.run(template, {"name": "menu"})
    assert (repo / "src/menu/mod.rs").read_bytes() == b"//! thing menu with {braces} and \\ backslash"
    assert lib.read_bytes() == (
        b"mod a;\r\nmod menu;\r\npub mod theme;\r\npub use a::a;\r\npub use menu::menu;\r\n"
    )


def test_new_refuses_the_whole_spec_and_writes_nothing_on_any_problem(repo):
    (repo / "lib.rs").write_bytes(b"mod a;\nmod a;\n")
    (repo / "exists.rs").write_bytes(b"keep")
    for body, message in (
        ('[[file]]\npath = "exists.rs"\ncontent = "x"\n', "already exists"),
        ('[[file]]\npath = "n.rs"\ncontent = "@@missing@@"\n', "unset keys"),
        ('[[file]]\npath = "n.rs"\ncontent = "x"\n[[insert]]\npath = "lib.rs"\nafter = "mod a;"\ntext = "t"\n', "occurs on 2"),
        ('[[file]]\npath = "n.rs"\ncontent = "x"\n[[insert]]\npath = "lib.rs"\nafter = "nowhere"\ntext = "t"\n', "occurs on 0"),
    ):
        with pytest.raises(SystemExit, match=message):
            new.run(spec(repo / "t.toml", body), {})
        assert not (repo / "n.rs").exists(), "a refused spec must not leave its new file behind"
        assert (repo / "lib.rs").read_bytes() == b"mod a;\nmod a;\n"
    assert (repo / "exists.rs").read_bytes() == b"keep"


def test_new_dry_run_writes_nothing(repo):
    new.run(spec(repo / "t.toml", '[[file]]\npath = "n.rs"\ncontent = "x"\n'), {}, dry_run=True)
    assert not (repo / "n.rs").exists()


def _git(repo, *args):
    env = dict(os.environ, GIT_AUTHOR_NAME="t", GIT_AUTHOR_EMAIL="t@t", GIT_COMMITTER_NAME="t", GIT_COMMITTER_EMAIL="t@t")
    return subprocess.run(["git", *args], cwd=repo, env=env, check=True, capture_output=True, text=True).stdout


def test_commit_takes_only_the_specs_lines_of_a_shared_file_and_whole_files(repo, monkeypatch):
    for key, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                       "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(key, value)
    shared = repo / "BACKLOG.md"
    shared.write_text("| A | row a |\n| B | row b |\n", encoding="utf-8")
    _git(repo, "add", "BACKLOG.md")
    _git(repo, "commit", "-q", "-m", "base")
    # Another session's uncommitted hunk on row A, then mine on row B (applied with the same spec).
    shared.write_text("| A | row a, theirs |\n| B | row b |\n", encoding="utf-8")
    mine = spec(repo / "mine.toml", '[[edit]]\npath = "BACKLOG.md"\nold = "row b"\nnew = "row b, mine"\n')
    edit.run(mine, root=repo)
    (repo / "code.rs").write_text("fn mine() {}\n", encoding="utf-8")
    commit.run("mine", ["code.rs"], [mine], [], root=repo)
    committed = _git(repo, "show", "HEAD:BACKLOG.md")
    assert committed == "| A | row a |\n| B | row b, mine |\n", "only my line, not theirs"
    assert _git(repo, "show", "HEAD:code.rs") == "fn mine() {}\n"
    assert shared.read_text(encoding="utf-8") == "| A | row a, theirs |\n| B | row b, mine |\n", "working tree untouched"
    assert _git(repo, "status", "--short", "BACKLOG.md").strip() == "M BACKLOG.md", "theirs left, unstaged"


def test_rename_replaces_whole_words_once_keeping_line_endings_and_exclusions(repo):
    (repo / "src").mkdir()
    (repo / "src" / "a.rs").write_bytes(
        b'"WPNAV_SPEED" WPNAV_SPEED_UP WPNAV_SPEED_DEFAULT_M_S XWPNAV_SPEED RTL_ALT RTL_ALTITUDE "5\\nRTL_ALT"\r\n')
    (repo / "src" / "keep.rs").write_bytes(b"WPNAV_SPEED\n")
    _git(repo, "add", "src")
    body = ('paths = ["src"]\nexclude = ["src/keep.rs"]\n[names]\n'
            'WPNAV_SPEED = "WP_SPD"\nWPNAV_SPEED_UP = "WP_SPD_UP"\nRTL_ALT = "RTL_ALT_M"\n')
    rename_spec = spec(repo / "r.toml", body)
    assert rename.run(rename_spec, dry_run=True, root=repo) == {repo / "src" / "a.rs": 4}
    assert (repo / "src" / "a.rs").read_bytes().startswith(b'"WPNAV_SPEED"'), "a dry run writes nothing"
    rename.run(rename_spec, root=repo)
    assert (repo / "src" / "a.rs").read_bytes() == (
        b'"WP_SPD" WP_SPD_UP WPNAV_SPEED_DEFAULT_M_S XWPNAV_SPEED RTL_ALT_M RTL_ALTITUDE "5\\nRTL_ALT_M"\r\n')
    assert (repo / "src" / "keep.rs").read_bytes() == b"WPNAV_SPEED\n", "an excluded path is untouched"
    # A rename that would feed another (a new name also renamed) is refused.
    with pytest.raises(SystemExit):
        rename.run(spec(repo / "bad.toml", 'paths = ["src"]\n[names]\nA_B = "C_D"\nC_D = "E_F"\n'), root=repo)


def test_commit_records_a_deleted_file(repo, monkeypatch):
    # A slice that deletes a module (FS-4, 2026-11-29) names the removed path as a --file.
    for key, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                       "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(key, value)
    (repo / "dead.rs").write_text("fn dead() {}\n", encoding="utf-8")
    (repo / "kept.rs").write_text("fn kept() {}\n", encoding="utf-8")
    _git(repo, "add", "dead.rs", "kept.rs")
    _git(repo, "commit", "-q", "-m", "base")
    (repo / "dead.rs").unlink()
    commit.run("delete", ["dead.rs"], [], [], root=repo)
    assert _git(repo, "ls-tree", "--name-only", "HEAD").split() == ["kept.rs"]
    assert _git(repo, "status", "--short", "--untracked-files=no").strip() == "", "the deletion is committed, nothing left"


def test_commit_accepts_native_nested_gitlink_and_spec_paths(repo, monkeypatch):
    for key, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                       "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(key, value)
    origin = repo / "origin"
    origin.mkdir()
    _git(origin, "init", "-q")
    (origin / "widget.txt").write_text("before\n", encoding="utf-8")
    _git(origin, "add", "widget.txt")
    _git(origin, "commit", "-q", "-m", "origin")
    link_path = Path("modules") / "widget"
    _git(repo, "-c", "protocol.file.allow=always", "submodule", "add", "-q", str(origin), str(link_path))
    shared = repo / "notes" / "shared.txt"
    shared.parent.mkdir()
    shared.write_text("theirs\nmine\n", encoding="utf-8")
    _git(repo, "add", str(shared.relative_to(repo)))
    _git(repo, "commit", "-q", "-m", "base")
    link = repo / link_path
    (link / "widget.txt").write_text("after\n", encoding="utf-8")
    _git(link, "add", "widget.txt")
    _git(link, "commit", "-q", "-m", "updated")
    expected = _git(link, "rev-parse", "HEAD").strip()
    shared.write_text("theirs changed\nmine\n", encoding="utf-8")
    native = str(shared.relative_to(repo))
    mine = spec(repo / "mine.toml", f"[[edit]]\npath = '{native}'\nold = 'mine'\nnew = 'mine changed'\n")
    edit.run(mine, root=repo)
    with pytest.raises(SystemExit, match="both a --file and a --spec"):
        commit.run("overlap", [native], [mine], [], root=repo)
    own = repo / "notes" / "own.txt"
    own.write_text("own\n", encoding="utf-8")
    staged = repo / "other.txt"
    staged.write_text("other\n", encoding="utf-8")
    _git(repo, "add", "other.txt")
    commit.run("nested", [str(own.relative_to(repo))], [mine], [str(link_path)], root=repo)
    assert _git(repo, "rev-parse", f"HEAD:{link_path.as_posix()}").strip() == expected
    assert _git(repo, "show", f"HEAD:{shared.relative_to(repo).as_posix()}") == "theirs\nmine changed\n"
    assert _git(repo, "show", f"HEAD:{own.relative_to(repo).as_posix()}") == "own\n"
    assert shared.read_text(encoding="utf-8") == "theirs changed\nmine changed\n"
    assert _git(repo, "status", "--short", str(shared.relative_to(repo))).strip().startswith("M ")
    assert _git(repo, "diff", "--cached", "--name-only").strip() == "other.txt"


def test_commit_fails_loudly_when_another_commit_lands_during_its_hooks(repo, monkeypatch):
    for key, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                       "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(key, value)
    (repo / "theirs.md").write_text("a\n", encoding="utf-8")
    _git(repo, "add", "theirs.md")
    _git(repo, "commit", "-q", "-m", "base")
    # Another session's commit lands while this one's pre-commit hook runs (2026-11-26: the hooks take minutes).
    hooks = repo / "hooks"
    hooks.mkdir()
    hook = hooks / "pre-commit"
    hook.write_text("#!/bin/sh\n"
                    "echo \"$GIT_INDEX_FILE\" >> .indexes\n"
                    "unset GIT_INDEX_FILE\n"
                    "[ -f .raced ] && exit 0\n"
                    "touch .raced\n"
                    "echo b > theirs.md\n"
                    "git add theirs.md && git commit -q --no-verify -m theirs\n", encoding="utf-8", newline="\n")
    hook.chmod(0o755)
    _git(repo, "config", "core.hooksPath", "hooks")
    (repo / "mine.rs").write_text("fn mine() {}\n", encoding="utf-8")
    # Git's ref lock refuses it (`cannot lock ref 'HEAD'`); the run must say so, never report a commit.
    with pytest.raises(SystemExit, match="git commit failed|while committing|did not move"):
        commit.run("mine", ["mine.rs"], [], [], root=repo)
    assert _git(repo, "log", "-1", "--format=%s").strip() == "theirs", "theirs stands, nothing of mine on it"
    # Each run's index and message are its own and removed: two sessions once shared `commit/index` and
    # `commit/message.txt`, and one committed the other's staged files under the other's message (2026-11-26).
    assert not [p.name for p in (repo / "target" / "scratch" / "commit").iterdir()], "nothing shared is left behind"
    commit.run("mine", ["mine.rs"], [], [], root=repo)
    assert _git(repo, "show", "HEAD:mine.rs") == "fn mine() {}\n", "the retry lands"
    first, second = (repo / ".indexes").read_text(encoding="utf-8").split()
    assert first != second, "each run stages in its own index"


def test_commit_refuses_a_spec_whose_change_is_not_in_the_working_tree(repo, monkeypatch):
    for key, value in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@t", "GIT_COMMITTER_NAME": "t",
                       "GIT_COMMITTER_EMAIL": "t@t"}.items():
        monkeypatch.setenv(key, value)
    (repo / "DONE.md").write_text("x\n", encoding="utf-8")
    _git(repo, "add", "DONE.md")
    _git(repo, "commit", "-q", "-m", "base")
    never_applied = spec(repo / "s.toml", '[[edit]]\npath = "DONE.md"\nold = "x"\nnew = "y"\n')
    with pytest.raises(SystemExit, match="not in the working tree"):
        commit.run("m", [], [never_applied], [], root=repo)


CARGO_LOG = r"""\
   Compiling tecs v0.1.0
     Running unittests src\lib.rs (target\debug\deps\tecs-1.exe)
running 2 tests
test a ... ok
test b ... FAILED
thread 'px4::b' (1) panicked at src\lib.rs:10:5:
assertion `left == right` failed
  left: 1
note: run with `RUST_BACKTRACE=1` environment variable to display a backtrace
test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.1s
     Running tests\it.rs (target\debug\deps\it-2.exe)
test result: ok. 3 passed; 0 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.0s
error: test failed, to rerun pass `-p tecs --lib`
"""


def test_test_command_forwards_features_before_the_cargo_filter(repo, monkeypatch):
    from agentkit.cli import main

    calls = []
    real_run = subprocess.run

    def fake_run(command, **kwargs):
        if command[0] != "cargo":
            return real_run(command, **kwargs)  # git, finding the repository root
        calls.append(command)
        kwargs["stdout"].write("test result: ok. 1 passed; 0 failed\\n")
        return subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(testcmd, "repo_root", lambda: repo)
    monkeypatch.setattr(testcmd.subprocess, "run", fake_run)
    assert main(["test", "gcs-vision", "camera", "--features", "screenshot,camera"]) == 0
    assert calls == [["cargo", "test", "-p", "gcs-vision", "--no-fail-fast",
                      "--features", "screenshot,camera", "--", "camera"]]


def test_test_summary_keeps_each_binary_result_and_each_panic():
    lines = testcmd.summarize(CARGO_LOG)
    assert lines[0] == r"  FAILED px4::b at src\lib.rs:10:5:"
    assert "    assertion `left == right` failed" in lines and "      left: 1" in lines
    assert r"src\lib.rs: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out; finished in 0.1s" in lines
    assert any(line.startswith(r"tests\it.rs: ok. 3 passed") for line in lines)
    assert not any("RUST_BACKTRACE" in line or "to rerun pass" in line for line in lines), "noise dropped"
    compile_error = "error[E0061]: this method takes 5 arguments\n  --> src/a.rs:76:22\n   |\n76 | x\n"
    assert testcmd.summarize(compile_error)[:2] == ["error[E0061]: this method takes 5 arguments", "  --> src/a.rs:76:22"]


def test_record_puts_the_entry_under_its_month_newest_first_and_writes_one_spec(repo):
    (repo / "DONE.md").write_text("# DONE\n\n## 1. 2026-11\n- older entry\n\n## 2. 2026-10\n", encoding="utf-8")
    (repo / "BACKLOG.md").write_text("| X-1 | open work |\n", encoding="utf-8")
    slice_spec = spec(repo / "x1.toml", 'month = "2026-11"\ndone = """\n- **X-1** done.\n"""\n'
                      '[[edit]]\npath = "BACKLOG.md"\nold = "| X-1 | open work |\\n"\nnew = ""\n')
    written = record.run(slice_spec, root=repo)
    assert (repo / "DONE.md").read_text(encoding="utf-8") == (
        "# DONE\n\n## 1. 2026-11\n- **X-1** done.\n- older entry\n\n## 2. 2026-10\n")
    assert (repo / "BACKLOG.md").read_text(encoding="utf-8") == ""
    assert written.parent.name == "record" and 'path = "DONE.md"' in written.read_text(encoding="utf-8")


def test_record_restores_every_file_when_the_backlog_gate_refuses(repo):
    (repo / "DONE.md").write_text("## 1. 2026-11\n", encoding="utf-8")
    (repo / "BACKLOG.md").write_text("| X-1 | open |\n", encoding="utf-8")
    (repo / "scripts").mkdir()
    (repo / "scripts" / "check-backlog.py").write_text(
        "import sys\nsys.exit(1 if 'DONE' in open('BACKLOG.md').read() else 0)\n", encoding="utf-8")
    (repo / "agentkit.toml").write_text(
        FIXTURE_CONFIG + 'gate = ["python", "scripts/check-backlog.py"]\n', encoding="utf-8")
    refused = spec(repo / "bad.toml", 'month = "2026-11"\ndone = "- e\\n"\n'
                   '[[edit]]\npath = "BACKLOG.md"\nold = "open"\nnew = "DONE"\n')
    with pytest.raises(SystemExit, match="restored"):
        record.run(refused, root=repo)
    assert (repo / "BACKLOG.md").read_text(encoding="utf-8") == "| X-1 | open |\n"
    assert (repo / "DONE.md").read_text(encoding="utf-8") == "## 1. 2026-11\n"


def test_gates_run_every_gate_in_order_and_fail_if_any_failed(repo, capsys):
    (repo / "fail.py").write_text("import sys\nprint('broke')\nsys.exit(3)\n", encoding="utf-8")
    (repo / "pass.py").write_text("print('fine')\n", encoding="utf-8")
    config = spec(repo / "gates.toml", f'[set.s]\ngates = [\n'
                  f'  {{ name = "first", run = [{sys.executable!r}, "fail.py"] }},\n'
                  f'  {{ name = "second", run = [{sys.executable!r}, "pass.py"] }},\n]\n')
    assert gates.run("s", config, root=repo) == 1
    out = capsys.readouterr().out
    assert "FAIL  first" in out and "PASS  second" in out, "the second ran after the first failed"
    assert "broke" in out and "GATES s: FAIL - 1 of 2 failed" in out


def test_probe_runs_the_probed_code_collects_its_lines_and_restores_it(repo):
    (repo / "code.txt").write_text("x = 1\n", encoding="utf-8")
    (repo / "show.py").write_text("print('noise')\nprint('P,' + open('code.txt').read().strip())\n", encoding="utf-8")
    probe_spec = spec(repo / "p.toml", f'run = "p"\ntest = [{sys.executable!r}, "show.py"]\n'
                      '[[probe]]\npath = "code.txt"\nold = "x = 1"\nnew = "x = 2"\n'
                      '[[collect]]\nprefix = "P,"\ncolumns = "line"\nout = "p.csv"\n')
    assert probe.run(probe_spec, root=repo) == 0
    assert (repo / "target" / "scratch" / "p" / "p.csv").read_text(encoding="utf-8") == "line\nx = 2\n"
    assert (repo / "code.txt").read_text(encoding="utf-8") == "x = 1\n", "restored"


def test_memory_export_mirrors_and_import_restores_without_removing(repo, tmp_path):
    private = tmp_path / "private"
    private.mkdir()
    (private / "MEMORY.md").write_text("- [A](a.md)\n", encoding="utf-8")
    (private / "a.md").write_text("fact a\n", encoding="utf-8")
    (private / "scratch.bin").write_bytes(b"not a note")
    stale = repo / "agents" / "memory" / "gone.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("removed upstream\n", encoding="utf-8")
    assert memory.export(private, root=repo) == (2, 0, 1)
    exported = repo / "agents" / "memory"
    assert sorted(p.name for p in exported.iterdir()) == ["MEMORY.md", "a.md"], "mirrored: notes only, stale gone"
    assert memory.export(private, root=repo) == (0, 2, 0), "a second export changes nothing"
    new_pc = tmp_path / "new_pc"
    new_pc.mkdir()
    (new_pc / "local.md").write_text("this PC's own note\n", encoding="utf-8")
    assert memory.import_(new_pc, root=repo) == 2
    assert (new_pc / "a.md").read_text(encoding="utf-8") == "fact a\n"
    assert (new_pc / "local.md").exists(), "import removes nothing"


def test_memory_dir_follows_claude_codes_munging():
    assert memory.default_memory_dir(Path("C:/code/cproj/focus/kria")).name == "memory"
    assert memory.default_memory_dir(Path("C:/code/cproj/focus/kria")).parent.name.endswith("code-cproj-focus-kria")


def test_log_reads_the_end_the_matches_with_context_and_the_test_totals(tmp_path, capsys):
    log = tmp_path / "run.log"
    log.write_text("\n".join([
        "   Compiling sim",
        "test a ... ok",
        "test result: ok. 3 passed; 0 failed; 1 ignored; 0 measured; 0 filtered out",
        "running 2 tests",
        "thread 'x' panicked at src/lib.rs:9:5:",
        "assertion failed",
        "test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 0 filtered out",
    ]) + "\n", encoding="utf-8")
    assert logcmd.tail(log, 2) == log.read_text(encoding="utf-8").splitlines()[-2:]
    capsys.readouterr()
    assert logcmd.grep(log, r"panicked", context=1) == [5]
    assert capsys.readouterr().out.splitlines() == [
        "4-running 2 tests", "5:thread 'x' panicked at src/lib.rs:9:5:", "6-assertion failed",
    ]
    assert logcmd.grep(log, r"test result", max_matches=1) == [3]
    assert logcmd.test_totals(log) == {"binaries": 2, "passed": 4, "failed": 1, "ignored": 1}
    assert logcmd.run(log, None, None, 0, 50, True) == 1, "a failed binary fails the totals"
    assert logcmd.run(log, None, r"no such line", 0, 50, False) == 1, "no match is visible in the exit status"
    with pytest.raises(SystemExit):
        logcmd.tail(tmp_path / "missing.log")


def test_logo_writes_the_svg_mask_png_and_ico_from_one_spec(tmp_path):
    from PIL import Image

    spec = tmp_path / "mark.toml"
    spec.write_text("""
size = 64
title = "Test mark"
[tile]
rx = 14
fill = "#101820"
[gradient]
from = "#ff0000"
to = "#0000ff"
[[polygon]]
points = [[8, 8], [56, 8], [56, 56], [8, 56]]
fill = "gradient"
[[circle]]
cx = 32
cy = 32
r = 4
fill = "#00ff00"
[out]
svg = "mark.svg"
mask_svg = "mask.svg"
png_dir = "png"
png_sizes = [16, 64]
ico = "mark.ico"
ico_sizes = [16, 32]
""", encoding="utf-8")
    assert logocmd.run(spec) == 0
    colour = (tmp_path / "mark.svg").read_text(encoding="utf-8")
    assert 'points="8,8 56,8 56,56 8,56"' in colour and 'fill="url(#fill)"' in colour and "#101820" in colour
    mask = (tmp_path / "mask.svg").read_text(encoding="utf-8")
    assert "linearGradient" not in mask and "#101820" not in mask, "the mask carries the shapes alone"
    assert mask.count('fill="#000000"') == 2
    big = Image.open(tmp_path / "png" / "mark-64.png").convert("RGBA")
    assert big.size == (64, 64)
    near_start, near_end = big.getpixel((10, 10)), big.getpixel((53, 53))
    assert near_start[0] > near_start[2] and near_end[2] > near_end[0], "the gradient runs red to blue, corner to corner"
    assert big.getpixel((32, 32))[1] > 200, "the circle is drawn over the polygon"
    assert big.getpixel((0, 0))[3] < 64, "the tile's rounded corner is transparent"
    assert (tmp_path / "png" / "mark-16.png").exists()
    assert Image.open(tmp_path / "mark.ico").info.get("sizes") == {(16, 16), (32, 32)}


def test_plot_texts_wrap_to_their_space_and_groups_keep_names_and_colours():
    long = "a panel title long enough to run past the edge of a narrow panel and into its neighbour, as it did"
    wrapped = plot._wrap(long, 3.0, plot.TITLE_PT)
    assert "\n" in wrapped and max(len(line) for line in wrapped.split("\n")) <= int(3.0 * plot.TITLE_CHARS_PER_INCH)
    assert plot._wrap("short", 6.0, plot.TITLE_PT) == "short", "a text that fits is left alone"
    assert plot._wrap(long, 3.0, plot.LEGEND_PT).count("\n") < wrapped.count("\n"), "smaller text fits more"
    named = {"group": "item", "label": "item {value}", "names": {"1": "here loiter"}}
    assert plot._group_label(named, 1) == "here loiter", "a name beats the template"
    assert plot._group_label(named, 2) == "item 2"
    assert plot._group_label({"group": "item"}, 3) == "item 3"
    colours = plot.Colours()
    first, second = colours.of("item", 0), colours.of("item", 1)
    assert first != second and colours.of("item", 0) == first, "a value keeps its colour in every panel"
    assert colours.of("item", "0") == first, "the same value read as text or a number"


def test_plot_omits_groups_and_skips_groups_with_nothing_to_draw(tmp_path):
    trace = tmp_path / "t.csv"
    trace.write_text("t,item,d\n0,-1,nan\n1,0,nan\n2,1,5\n3,1,6\n", encoding="utf-8")
    drawn = []
    real = plot._draw
    plot._draw = lambda ax, xs, ys, style, colour, label, width: drawn.append(label)
    try:
        spec = {
            "source": {"run": {"path": str(trace), "types": {"item": "int"}}},
            "panel": [{"series": [{"x": "t", "y": "d", "group": "item", "omit": [-1],
                                   "names": {"0": "leg", "1": "loiter"}}]}],
        }
        plot.render(spec, tmp_path / "p.png")
    finally:
        plot._draw = real
    assert drawn == ["loiter"], "-1 omitted; the leg has no distance to draw, so it is neither drawn nor listed"


def test_a_quiet_cargo_failure_is_killed_not_broken(repo, monkeypatch):
    """`cargo test -q` names a failed test as `path --- FAILED`, with no `test path ... FAILED` line."""
    source = repo / "lib.rs"
    source.write_text("let good = 1;\n", encoding="utf-8")
    output = ("running 2 tests\ntests::guards_it --- FAILED\n.\n\nfailures:\n    tests::guards_it\n\n"
              "test result: FAILED. 1 passed; 1 failed; 0 ignored; 0 measured; 9 filtered out\n")
    monkeypatch.setattr(mutant.subprocess, "run", lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 101, output, ""))
    outcome = mutant.run_one(mutant.Mutant("quiet", "lib.rs", "good", "bad", ["cargo"]), repo, repo, 1)
    assert (outcome.verdict, outcome.failed_tests) == ("KILLED", ["tests::guards_it"])


def test_table_rms_interpolates_the_reference_on_aligned_clocks(tmp_path, capsys):
    # The reference on seconds, the measured series on milliseconds offset by 1 s: y = 2x against y = 2x + 0.5 in a
    # window, so the difference is exactly 0.5 there; the reference is interpolated between its samples.
    reference = tmp_path / "truth.csv"
    reference.write_text("t_s,v\n" + "".join(f"{t},{2 * t}\n" for t in range(0, 11)))
    measured = tmp_path / "estimate.csv"
    measured.write_text("t_ms,v\n" + "".join(f"{1000 + 250 * k},{2 * (0.25 * k) + 0.5}\n" for k in range(0, 41)))
    result = tablecmd.rms(f"{measured}:t_ms:v:-1:0.001", f"{reference}:t_s:v", start=2.0, end=6.0)
    assert result["samples"] == 17
    assert abs(result["rms"] - 0.5) < 1e-9 and abs(result["mean"] - 0.5) < 1e-9
    assert "rms 0.5000" in capsys.readouterr().out


def test_fmt_applies_only_the_hunks_on_changed_lines(tmp_path):
    # A repository with a CRLF file whose line 2 is someone else's unformatted line and line 4 ours, changed since
    # HEAD; the check suggests a hunk on each (one of them two changes between context), only ours is taken.
    def git(*args):
        subprocess.run(["git", *args], cwd=tmp_path, check=True, capture_output=True)

    git("init", "-q")
    git("config", "user.email", "t@example.invalid")
    git("config", "user.name", "t")
    source = tmp_path / "a.rs"
    source.write_bytes(b"fn a() {\r\n    let x=1;\r\n}\r\nfn b() {}\r\n")
    git("add", "a.rs")
    git("commit", "-q", "-m", "base")
    source.write_bytes(b"fn a() {\r\n    let x=1;\r\n}\r\nfn b() { let y=2; let z=3; }\r\n")
    check = (
        f"Diff in {source}:2:\n-    let x=1;\n+    let x = 1;\n }}\n"
        f"Diff in {source}:4:\n-fn b() {{ let y=2; let z=3; }}\n+fn b() {{\n+    let y = 2;\n+    let z = 3;\n+}}\n"
        f"Diff in {tmp_path / 'child.rs'}:1:\n-x\n+y\n"
    )
    hunks = fmt.parse_check(check, source)
    assert [h.start for h in hunks] == [2, 4], "the child module's hunk is not the file's"
    changed = fmt.changed_lines(source, "HEAD")
    assert changed == {4}
    assert fmt.apply(source, hunks, changed) == 1
    assert source.read_bytes() == b"fn a() {\r\n    let x=1;\r\n}\r\nfn b() {\r\n    let y = 2;\r\n    let z = 3;\r\n}\r\n"


def test_fmt_takes_a_path_from_a_subfolder_and_reports_a_formatter_that_failed(repo, monkeypatch, capsys):
    # The formatter runs from the root: a path relative to a subfolder reached it as no file, and its error read as
    # "0 of 0 hunks", a formatted file.
    folder = repo / "src"
    folder.mkdir()
    (folder / "a.rs").write_text("x\\n")
    monkeypatch.chdir(folder)
    exists = [sys.executable, "-c", "import os, sys; sys.exit(0 if os.path.isfile(sys.argv[1]) else 'no such file')"]
    assert fmt.run([Path("a.rs")], check=exists) == 0
    assert fmt.run([Path("missing.rs")], check=exists) == 1
    assert "the formatter failed: no such file" in capsys.readouterr().out


def test_fmt_reads_a_submodule_file_from_its_own_repository(tmp_path):
    # To the outer repository the file is untracked, which means "every line is yours": whole files were reformatted.
    inner = tmp_path / "module"
    inner.mkdir()
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    source = inner / "a.rs"
    source.write_bytes(b"one\ntwo\n")
    for args in (["init", "-q"], ["add", "a.rs"],
                 ["-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-q", "-m", "base"]):
        subprocess.run(["git", *args], cwd=inner, check=True, capture_output=True)
    source.write_bytes(b"one\nTWO\n")
    assert fmt.changed_lines(source, "HEAD") == {2}
    (inner / "new.rs").write_bytes(b"x\n")
    assert fmt.changed_lines(inner / "new.rs", "HEAD") is None


def test_fmt_refuses_a_hunk_that_reflows_lines_you_did_not_change(tmp_path):
    # One entry added to a table: rustfmt's hunk rewrapped every entry of it. Your line alone is not enough to take it.
    source = tmp_path / "t.rs"
    table = "a(1),\\nb(2),\\nc(3),\\nd(4),\\nmine(5),\\n"
    source.write_text(table)
    reflow = fmt.Hunk(1, ["-a(1),", "-b(2),", "-c(3),", "-d(4),", "-mine(5),", "+a(1), b(2), c(3), d(4), mine(5),"])
    assert reflow.layout_only()
    assert fmt.apply(source, [reflow], {5}) == 0
    assert source.read_text() == table
    # Your own rewrap, with a bracket line beside it, is still taken.
    own = fmt.Hunk(1, ["-f(a,b)", "-;", "+f(a, b);"])
    source.write_text("f(a,b)\\n;\\n")
    assert fmt.apply(source, [own], {1}) == 1


def test_fmt_hunk_with_two_changes_replaces_its_whole_span():
    hunk = fmt.Hunk(10, [" a", "-b", "+B", " c", "-d", "+D1", "+D2", " e"])
    assert hunk.replaced() == (10, 15, ["a", "B", "c", "D1", "D2", "e"], {11, 13})


def test_fmt_refuses_half_a_reorder(tmp_path):
    # rustfmt sorting `mod` lines prints the removal apart from the insertion: the removal alone, on a changed line,
    # must not be taken (it dropped five module declarations once).
    source = tmp_path / "m.rs"
    source.write_text("mod b;\nmod a;\nmod c;\n")
    removal = fmt.Hunk(1, ["-mod b;", " mod a;"])
    assert not removal.layout_only()
    assert fmt.apply(source, [removal], {1}) == 0
    assert source.read_text() == "mod b;\nmod a;\nmod c;\n"
    assert fmt.Hunk(1, ["-f(a,b)", "+f(", "+    a,", "+    b,", "+)"]).layout_only(), "a rewrap with a trailing comma"
