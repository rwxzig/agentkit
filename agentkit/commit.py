"""`agentkit commit -m MSG [--file PATH] [--spec SPEC] [--gitlink PATH]`: commit only your own lines.

Shared files (BACKLOG.md, DONE.md, RESUME.md) often carry another session's uncommitted hunks beside yours. Committing
them whole would take those along; this commits HEAD's text with your edit specs applied (the same specs that made
your change, `agentkit edit`), so only your lines go in, whatever else sits in the working tree:

    --file PATH     a file that is wholly yours: its working-tree content is committed (a deleted one, as deleted)
    --spec SPEC     an edit spec whose edits are applied to HEAD's version of each file it names
    --gitlink PATH  a submodule: its current HEAD is recorded

It refuses a spec whose `new` text is not in the working tree (the commit would not match the work), stages
everything in a temporary index (`target/scratch/commit/index`), prints the staged stat, commits (the hooks run as
usual), then resets the default index's entries for those paths to the new HEAD so `git status` shows only what is
left. Nothing in the working tree is touched.
"""
from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from .edit import load
from .textfile import CRLF, LF, repo_root, scratch_dir


def _git(root: Path, *args: str, env: dict | None = None, data: bytes | None = None) -> str:
    result = subprocess.run(["git", *args], cwd=root, env=env, input=data, capture_output=True)
    if result.returncode != 0:
        raise SystemExit(f"git {' '.join(args)} failed:\n{result.stderr.decode('utf-8', 'replace')}")
    return result.stdout.decode("utf-8", "replace")


def head_with_specs(specs: list[Path], root: Path) -> dict[str, str]:
    """Each file the specs name: HEAD's text (LF) with the specs' edits applied, all or nothing."""
    texts: dict[str, str] = {}
    errors = []
    for spec in specs:
        for number, edit in enumerate(load(spec), 1):
            path = Path(edit.path).as_posix()
            if path not in texts:
                texts[path] = _git(root, "show", f"HEAD:{path}").replace(CRLF, LF)
            found = texts[path].count(edit.old)
            if found != edit.count:
                errors.append(f"{spec.name} edit {number} ({edit.path}): `old` occurs {found} times in HEAD, expected "
                              f"{edit.count}")
                continue
            working = (root / edit.path).read_bytes().decode("utf-8").replace(CRLF, LF)
            if edit.new and edit.new not in working:
                errors.append(f"{spec.name} edit {number} ({edit.path}): its `new` text is not in the working tree")
                continue
            texts[path] = texts[path].replace(edit.old, edit.new)
    if errors:
        raise SystemExit("refused, nothing committed:\n  " + "\n  ".join(errors))
    return texts


def run(message: str, files: list[str], specs: list[Path], gitlinks: list[str], root: Path | None = None) -> str:
    root = root or repo_root()
    if not (files or specs or gitlinks):
        raise SystemExit("nothing to commit: give --file, --spec or --gitlink")
    texts = head_with_specs(specs, root)
    files = [Path(path).as_posix() for path in files]
    gitlinks = [Path(path).as_posix() for path in gitlinks]
    overlap = set(texts) & set(files)
    if overlap:
        raise SystemExit(f"both a --file and a --spec name {sorted(overlap)}: choose one")
    folder = scratch_dir("commit", root)
    # One index per run: two sessions committing at once shared `commit/index`, and one's commit then never landed
    # while it reported success (2026-11-26).
    index = folder / f"index-{os.getpid()}-{time.time_ns()}"
    env = dict(os.environ, GIT_INDEX_FILE=str(index.resolve()))
    base = _git(root, "rev-parse", "HEAD").strip()
    _git(root, "read-tree", base, env=env)
    for path, text in texts.items():
        blob = _git(root, "hash-object", "-w", "--stdin", f"--path={path}", data=text.encode("utf-8")).strip()
        _git(root, "update-index", "--add", "--cacheinfo", f"100644,{blob},{path}", env=env)
    for path in files:
        # `--remove`: a path deleted from the working tree is committed as deleted.
        _git(root, "update-index", "--add", "--remove", "--", path, env=env)
    for path in gitlinks:
        commit = _git(root / path, "rev-parse", "HEAD").strip()
        _git(root, "update-index", "--add", "--cacheinfo", f"160000,{commit},{path}", env=env)
    stat = _git(root, "diff", "--cached", "--stat", env=env)
    if not stat.strip():
        raise SystemExit("nothing to commit: the staged files equal HEAD")
    print(stat, end="")
    message_file = folder / f"message-{index.name}.txt"
    message_file.write_text(message, encoding="utf-8")
    try:
        committed = subprocess.run(["git", "commit", "-q", "-F", str(message_file)], cwd=root, env=env)
    finally:
        index.unlink(missing_ok=True)
        message_file.unlink(missing_ok=True)
    if committed.returncode != 0:
        raise SystemExit(f"git commit failed ({committed.returncode}); the default index is untouched")
    # The commit must have landed on the HEAD its tree was built from: another commit landing meanwhile (the hooks take
    # minutes) leaves this tree without that commit's changes, so committing it would revert them.
    head_now = _git(root, "rev-parse", "HEAD").strip()
    if head_now == base:
        raise SystemExit("git commit reported success but HEAD did not move: nothing was committed")
    parent = _git(root, "rev-parse", "HEAD^").strip()
    if parent != base:
        raise SystemExit(f"HEAD moved from {base[:10]} to {parent[:10]} while committing: {head_now[:10]} was built on "
                         f"{base[:10]}'s tree and may revert {parent[:10]}'s changes; inspect it before anything else")
    paths = sorted(set(texts) | set(files) | set(gitlinks))
    _git(root, "reset", "-q", "--", *paths)
    head = _git(root, "log", "--oneline", "-1").strip()
    print(head)
    return head
