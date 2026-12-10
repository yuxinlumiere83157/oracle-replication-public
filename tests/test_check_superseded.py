"""ANCHOR-INPLACE (owner decision 2026-11-14 ~13:25 item 1): the unlabelled local-anchor analysis is superseded in place.

Pins the four SHA-256 values independently of scripts/check_superseded.py, runs the check on this repository (it is
part of `make test`), and exercises it on a synthetic git tree: what it flags, what it allows, and the integrity
failures. Offline; touches nothing in the repository.
"""
from __future__ import annotations

import hashlib
import importlib.util
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
SCRIPT = ROOT / "scripts" / "check_superseded.py"
RUN = Path("runs") / "2026-11-13" / "local-main-paired-212206"
OLD_DIR = RUN / "analysis"
NEW_DIR = Path("runs") / "2026-11-14" / "local-main-analysis-xr-f5"
OLD_SHA256 = {"analysis.json": "2d418b6aeeacec811d24f528d9e41de64a5a744170a498c4442f1a6c2687f8ef",
              "analysis.md": "1e79fccea7147110effc89d7b4df7db0b9334120ee49132033dd59def3deeab7"}
NEW_SHA256 = {"analysis.json": "8dd2a581a2a1264bb3228950a4591786efe4a9d731d83c7da6291721710d0f43",
              "analysis.md": "f72d617dfbdf8ea05e35e1e731f47da85eb412624da439cacd0fc07f1c755600"}


def _load():
    spec = importlib.util.spec_from_file_location("check_superseded", SCRIPT)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod                       # dataclasses look the module up while the class is built
    spec.loader.exec_module(mod)
    return mod


CS = _load()


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _is_git_checkout(d: Path) -> bool:
    if shutil.which("git") is None:
        return False
    return subprocess.run(["git", "-C", str(d), "rev-parse", "--show-toplevel"], capture_output=True).returncode == 0


needs_repo = pytest.mark.skipif(not (_is_git_checkout(ROOT) and (ROOT / OLD_DIR / "analysis.json").exists()),
                                reason="needs the git checkout with the committed local-anchor run")


@needs_repo
def test_old_files_in_place_byte_identical_and_note_points_to_new():
    for name in OLD_SHA256:
        assert _sha(ROOT / OLD_DIR / name) == OLD_SHA256[name], name          # superseded in place, bytes unchanged
        assert _sha(ROOT / NEW_DIR / name) == NEW_SHA256[name], name
    note = (ROOT / OLD_DIR / "SUPERSEDED.md").read_text()
    for name in OLD_SHA256:
        assert (OLD_DIR / name).as_posix() in note and (NEW_DIR / name).as_posix() in note, name
        assert OLD_SHA256[name] in note and NEW_SHA256[name] in note, name
    assert (ROOT / OLD_DIR / "EXPLORATORY.md").exists()
    # the script's registry carries the same values (one source would let a silent edit pass both)
    (entry,) = [e for e in CS.REGISTRY if e["id"] == "local-anchor-main-analysis"]
    assert entry["old"] == {(OLD_DIR / k).as_posix(): v for k, v in OLD_SHA256.items()}
    assert entry["new"] == {(NEW_DIR / k).as_posix(): v for k, v in NEW_SHA256.items()}


@needs_repo
def test_repo_cites_no_superseded_file_as_current():
    problems, bad, ok, n = CS.run(ROOT)
    assert problems == [], problems
    assert bad == [], "\n".join(map(str, bad))
    assert n > 0
    r = subprocess.run([PY, "-I", str(SCRIPT)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "0 integrity problems; 0 citations outside allowed records" in r.stdout


# ---------------------------------------------------------------- synthetic tree
OLD_PATH = (OLD_DIR / "analysis.md").as_posix()
PY_JOIN = 'ROOT / "runs" / "2026-11-13" / "local-main-paired-212206" / "analysis" / "analysis.json"'
FILES = {
    # path: (text, expected flagged line numbers)
    "README.md": (f"# r\nThe analysis is `{OLD_PATH}`.\n", [2]),
    "LEDGER.md": ("- local anchor main: old json 2d418b6a… (P10)\n", [1]),
    "HANDOFF.md": (f"index\n- see {OLD_DIR.as_posix()}/\n", [2]),                 # the index is a living document
    "docs/brace.md": (f"`{OLD_DIR.as_posix()}/analysis.{{md,json}}`\n", [1]),
    "scripts/use_old.py": (f"P = {PY_JOIN}\n", [1]),
    "scripts/join.py": ('os.path.join("local-main-paired-212206", "analysis")\n', [1]),
    "docs/ok.md": (f"`{NEW_DIR.as_posix()}/analysis.md` (current)\n"
                   f"raw: `{RUN.as_posix()}/samples.tsv`, notes `{OLD_DIR.as_posix()}/EXPLORATORY.md`, "
                   f"`{OLD_DIR.as_posix()}/SUPERSEDED.md`\n"
                   f"`analyse_pairs.py {RUN.as_posix()} --stages main --out-dir {NEW_DIR.as_posix()}`\n"
                   'P = RUN / "local-main-paired-212206" / "analysis" / "EXPLORATORY.md"\n'
                   "new sha 8dd2a581, unrelated hex 92d418b6a\n", []),
    "handoffs/OLD-TASK.md": (f"committed `{OLD_PATH}`\n", []),                      # archived task record
    "handoffs/OLD-TASK/notes.md": (f"`{OLD_PATH}` 2d418b6a\n", []),
    "reviews/old-review.md": (f"Evidence: `{OLD_PATH}`\n", []),
}


def _git(d: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(d), *args], check=True, capture_output=True)


def _tree(tmp: Path, files: dict[str, tuple[str, list[int]]]) -> Path:
    root = tmp / "repo"
    for d in (OLD_DIR, NEW_DIR):
        (root / d).mkdir(parents=True)
    for name in OLD_SHA256:
        shutil.copy(ROOT / OLD_DIR / name, root / OLD_DIR / name)
        shutil.copy(ROOT / NEW_DIR / name, root / NEW_DIR / name)
    for name in ("SUPERSEDED.md", "EXPLORATORY.md"):
        shutil.copy(ROOT / OLD_DIR / name, root / OLD_DIR / name)
    for rel, (text, _) in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(text)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    (root / "untracked.md").write_text(f"`{OLD_PATH}`\n")                          # untracked: not scanned
    (root / "bin.dat").write_bytes(b"\0\0" + OLD_PATH.encode())
    _git(root, "add", "bin.dat")                                                    # binary: not scanned
    return root


@needs_repo
def test_check_flags_living_docs_and_allows_records(tmp_path):
    root = _tree(tmp_path, FILES)
    problems, bad, ok, _ = CS.run(root)
    assert problems == []
    got = sorted({(h.path, h.line) for h in bad})
    want = sorted((p, ln) for p, (_, lines) in FILES.items() for ln in lines)
    assert got == want, "\n".join(map(str, bad))
    assert {h.kind for h in bad if h.path == "LEDGER.md"} == {"sha256"}
    allowed_paths = {h.path for h in ok}
    assert {"handoffs/OLD-TASK.md", "handoffs/OLD-TASK/notes.md", "reviews/old-review.md",
            OLD_DIR.joinpath("SUPERSEDED.md").as_posix()} <= allowed_paths
    r = subprocess.run([PY, "-I", str(SCRIPT), "--root", str(root)], capture_output=True, text=True)
    assert r.returncode == 1 and "CITES SUPERSEDED: README.md:2:" in r.stdout, r.stdout
    assert NEW_DIR.joinpath("analysis.md").as_posix() in r.stdout                  # tells the reader what to cite


@needs_repo
def test_clean_tree_passes(tmp_path):
    clean = {k: v for k, v in FILES.items() if not v[1]}
    root = _tree(tmp_path, clean)
    r = subprocess.run([PY, "-I", str(SCRIPT), "--root", str(root)], capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr


@needs_repo
@pytest.mark.parametrize("damage", ["old_bytes", "new_bytes", "note_missing", "note_lacks_sha", "old_untracked"])
def test_integrity_failures(tmp_path, damage):
    root = _tree(tmp_path, {})
    if damage == "old_bytes":
        with (root / OLD_DIR / "analysis.md").open("a") as fh:
            fh.write("\n")
    elif damage == "new_bytes":
        (root / NEW_DIR / "analysis.json").write_text("{}\n")
    elif damage == "note_missing":
        _git(root, "rm", "-q", "--cached", (OLD_DIR / "SUPERSEDED.md").as_posix())
        (root / OLD_DIR / "SUPERSEDED.md").unlink()
    elif damage == "note_lacks_sha":
        p = root / OLD_DIR / "SUPERSEDED.md"
        p.write_text(p.read_text().replace(NEW_SHA256["analysis.md"], "f72d617d…"))
    elif damage == "old_untracked":
        _git(root, "rm", "-q", "--cached", (OLD_DIR / "analysis.json").as_posix())
    problems, bad, _, _ = CS.run(root)
    assert len(problems) == 1, problems
    r = subprocess.run([PY, "-I", str(SCRIPT), "--root", str(root)], capture_output=True, text=True)
    assert r.returncode == 1 and "INTEGRITY:" in r.stdout, r.stdout


def test_not_a_git_checkout(tmp_path):
    r = subprocess.run([PY, "-I", str(SCRIPT), "--root", str(tmp_path)], capture_output=True, text=True,
                       env={"PATH": "/usr/bin:/bin", "GIT_CEILING_DIRECTORIES": str(tmp_path.parent)})
    assert r.returncode == 2, r.stdout + r.stderr
