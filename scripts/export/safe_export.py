"""Shared safety rules for the export scripts, plus a read-only pattern scan.

Usage (scan only; writes nothing and unpacks nothing to disk):
    uv run python scripts/export/safe_export.py examples dataset demo/runs.tar.xz

An exporter reads and validates its whole source into a Bundle in memory, then calls publish().
publish() scans the bundle, builds it in a private temporary directory beside the target,
verifies checksums and renames it into place. The target must be new or empty, and no step can
replace an existing file. A clean pattern scan does not prove that no secrets exist.
"""

import argparse
import hashlib
import json
import lzma
import os
import re
import shutil
import stat
import sys
import tarfile
import tempfile
import zlib
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[2]
# Recorded results, committed snapshots and evaluation inputs: never an export destination.
PROTECTED = (".git", "dataset", "demo", "docs", "examples", "patches", "proposals", "runs",
             "vendor")
MAX_SCAN_BYTES = 64 * 1024 * 1024
SAFE_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*\Z")
HOME_PATHS = re.compile(
    r"/home/[A-Za-z0-9_.-]+(/Documents/hackathon[A-Za-z0-9_-]*|/migrationlab)?")

PATTERNS = {name: re.compile(rx, re.IGNORECASE) for name, rx in {
    "authorization": r"authorization",
    "bearer token": r"bearer\s+[A-Za-z0-9]",
    "JWT": r"eyJ[A-Za-z0-9_-]{20,}",
    "sk- key": r"\bsk-(?:[a-z0-9]+-)*[A-Za-z0-9_]{10,}",
    "Langfuse key": r"[sp]k-lf-",
    "private key": r"BEGIN [A-Z ]*PRIVATE KEY",
    "AWS key id": r"(?-i:\b(?:AKIA|ASIA)[A-Z0-9]{16}\b)",
    "GitHub token": r"\b(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})",
    "Hugging Face token": r"\bhf_[A-Za-z0-9]{20,}",
    "NVIDIA key": r"\bnvapi-[A-Za-z0-9_-]{10,}",
    # saleor:saleor is Saleor's public local default, not a credential.
    "password in URL": r"\b[a-z][a-z0-9+]*://(?!saleor:saleor@)[^\s/:@\"'<>]+:[^\s/@\"'<>]+@",
    "personal email": r"@gmail\.com",
    "home path": r"(?-i:/(?:home|Users)/[A-Za-z0-9_.-]+)",
}.items()}


class ExportError(Exception):
    """The export was refused. Nothing that already existed has been changed."""


def sanitize(text: str) -> str:
    """Replace the repository path and home paths."""
    for path, label in ((ROOT, "<repo>"), (Path.home(), "<home>")):
        if len(path.parts) > 1:
            text = re.sub(re.escape(str(path)) + r"(?![A-Za-z0-9_.-])", label, text)
    return HOME_PATHS.sub(lambda m: "<repo>" if m.group(1) else "<home>", text)


def findings(text: str) -> list[str]:
    """Names of the patterns that match. The matched text is never returned."""
    return [name for name, rx in PATTERNS.items() if rx.search(text)]


def safe_name(value, what: str) -> str:
    if not isinstance(value, str) or not SAFE_NAME.match(value):
        raise ExportError(f"{what} {value!r} is not a plain file name")
    return value


# --- reading the source ---------------------------------------------------------------------

def read_text(path: Path, base: Path, errors: str = "strict") -> str:
    """Read a regular file under `base`; a symlink anywhere below `base` is refused."""
    try:
        parts = path.relative_to(base).parts
    except ValueError as e:
        raise ExportError(f"{path}: outside {base}") from e
    below = [base.joinpath(*parts[:n]) for n in range(1, len(parts) + 1)]
    if (".." in parts or path.is_symlink() or any(p.is_symlink() for p in below)
            or not path.resolve().is_relative_to(base.resolve())):
        raise ExportError(f"{path}: symlink or outside {base}")
    if not path.is_file():
        raise ExportError(f"{path}: missing or not a regular file")
    try:
        return path.read_bytes().decode("utf-8", errors)
    except UnicodeDecodeError as e:
        raise ExportError(f"{path}: not UTF-8 text") from e


def parse_json(text: str, where, kind: type = object):
    try:
        value = json.loads(text)
    except ValueError as e:
        raise ExportError(f"{where}: malformed JSON ({e})") from e
    if not isinstance(value, kind):
        raise ExportError(f"{where}: expected a JSON {kind.__name__}")
    return value


def parse_jsonl(text: str, where) -> list[dict]:
    return [parse_json(line, f"{where}:{n}", dict)
            for n, line in enumerate(text.split("\n"), 1) if line.strip()]


def read_checked(path: Path, base: Path, errors: str = "strict") -> str:
    """read_text, and refuse .json/.jsonl content that does not parse."""
    text = read_text(path, base, errors)
    if path.suffix == ".json":
        parse_json(text, path)
    elif path.suffix == ".jsonl":
        parse_jsonl(text, path)
    return text


# --- building and publishing ----------------------------------------------------------------

class Bundle:
    """Sanitized files held in memory until the whole export is known to be valid."""

    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.mtimes: dict[str, int] = {}

    def add(self, rel: str, text: str, mtime_ns: int | None = None) -> None:
        parts = PurePosixPath(rel).parts
        if not parts or rel.startswith("/") or ".." in parts or "\0" in rel:
            raise ExportError(f"unsafe output path {rel!r}")
        if rel in self.files:
            raise ExportError(f"duplicate output path {rel!r}")
        text = sanitize(text)
        hits = findings(rel + "\n" + text)
        if hits:
            raise ExportError(f"{rel}: matches sensitive pattern(s): {', '.join(hits)}")
        self.files[rel] = text.encode("utf-8")
        if mtime_ns is not None:
            self.mtimes[rel] = mtime_ns

    def sha256(self) -> dict[str, str]:
        return {rel: hashlib.sha256(data).hexdigest() for rel, data in sorted(self.files.items())}


def check_target(out, sources=(), allow=(), archive: bool = False) -> Path:
    """Resolve `out`; refuse it unless it is new or empty and outside protected directories.

    `allow` names PROTECTED entries the caller may add a new directory to.
    """
    out = Path(out)
    if ".." in out.parts:
        raise ExportError(f"{out}: '..' is not allowed in an output path")
    out = Path(os.path.abspath(out))
    try:
        target = out.parent.resolve(strict=True) / out.name
    except OSError as e:
        raise ExportError(f"{out.parent}: the parent directory must already exist") from e
    guarded = [ROOT / name for name in PROTECTED if name not in allow] + list(sources)
    for guard in (Path(g).resolve() for g in guarded):
        if target == guard or guard in target.parents or target in guard.parents:
            raise ExportError(f"{target}: overlaps protected directory {guard}")
    if target.is_symlink():
        raise ExportError(f"{target}: is a symlink")
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        raise ExportError(f"{target}: already exists and is not an empty directory")
    if archive and os.path.lexists(archive_path(target)):
        raise ExportError(f"{archive_path(target)}: already exists")
    return target


def archive_path(target: Path) -> Path:
    # Not with_suffix(): that would map "runs.v2" onto an unrelated "runs.tar.xz".
    return target.with_name(target.name + ".tar.xz")


def _anonymous(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def _verify(found: dict[str, str], bundle: Bundle, what: str) -> None:
    if found != bundle.sha256():
        raise ExportError(f"{what}: files or checksums differ from the validated source")


def _pack(tree: Path, packed: Path, name: str, bundle: Bundle) -> None:
    with tarfile.open(packed, "x:xz") as tar:
        tar.add(tree, arcname=name, filter=_anonymous)
    with tarfile.open(packed, "r:xz") as tar:
        _verify({m.name.removeprefix(name + "/"):
                 hashlib.sha256(tar.extractfile(m).read()).hexdigest()
                 for m in tar if m.isfile()}, bundle, "archive")


def publish(out, bundle: Bundle, sources=(), allow=(), archive: bool = False) -> Path:
    """Write the bundle to `out` (and `out`.tar.xz). Never replaces an existing file."""
    if not bundle.files:
        raise ExportError("nothing to export")
    target = check_target(out, sources, allow, archive)
    stage = Path(tempfile.mkdtemp(prefix=f".{target.name}.partial-", dir=target.parent))
    tree, packed, final = stage / "tree", stage / "archive", archive_path(target)
    try:
        tree.mkdir()
        for rel, data in bundle.files.items():
            dst = tree / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            with dst.open("xb") as f:
                f.write(data)
            if rel in bundle.mtimes:
                os.utime(dst, ns=(bundle.mtimes[rel],) * 2)
        _verify({p.relative_to(tree).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                 for p in tree.rglob("*") if p.is_file()}, bundle, "export")
        if archive:
            _pack(tree, packed, target.name, bundle)
            os.link(packed, final)      # unlike rename, fails if the name was taken meanwhile
        os.rename(tree, target)         # fails unless target is absent or an empty directory
    except BaseException as e:
        # Withdraw the archive only if it is the one linked above and the directory never landed.
        if tree.exists() and packed.exists() and final.exists() and final.samefile(packed):
            final.unlink()
        if isinstance(e, OSError):
            raise ExportError(f"could not publish {target}: {e}") from e
        raise
    finally:
        shutil.rmtree(stage, ignore_errors=True)
    return target


def run_cli(export, argv=None) -> int:
    try:
        return export(argv)
    except (ExportError, OSError) as e:
        print(f"export refused: {e}", file=sys.stderr)
        return 1


# --- scanning existing snapshots --------------------------------------------------------------

def _scan_bytes(name: str, data: bytes, report: dict) -> None:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        report["unscanned"].append((name, "not UTF-8 text"))
        return
    report["scanned"] += 1
    report["findings"] += [(name, hit) for hit in findings(name + "\n" + text)]


def _scan_file(path: Path, report: dict) -> None:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode):
        report["unscanned"].append((str(path), "symlink or special file"))
    elif tarfile.is_tarfile(path):
        with tarfile.open(path) as tar:
            for m in tar:
                name = f"{path}!{m.name}"
                if m.isdir():
                    continue
                if not m.isfile() or m.size > MAX_SCAN_BYTES:
                    report["unscanned"].append((name, "link, special or too large"))
                else:
                    _scan_bytes(name, tar.extractfile(m).read(), report)
    elif info.st_size > MAX_SCAN_BYTES:
        report["unscanned"].append((str(path), "too large"))
    else:
        _scan_bytes(str(path), path.read_bytes(), report)


def _entries(top: Path, onerror):
    """Every non-directory below `top`, plus symlinks to directories, which are not entered."""
    for folder, dirs, files in os.walk(top, onerror=onerror, followlinks=False):
        dirs.sort()
        links = [d for d in dirs if os.path.islink(os.path.join(folder, d))]
        yield from (Path(folder, name) for name in sorted(files + links))


def scan(paths) -> dict:
    """Scan files, directories and tar archives without changing or unpacking anything.

    Symlinks are never followed, including in the parents of a given path. Whatever cannot be
    read is listed as unscanned, and the rest is still scanned.
    """
    report = {"scanned": 0, "findings": [], "unscanned": []}

    def gap(path, error):
        why = "missing" if isinstance(error, FileNotFoundError) else "unreadable"
        report["unscanned"].append((str(path), f"{why} ({type(error).__name__})"))

    for top in map(Path, paths):
        try:
            if any(p.is_symlink() for p in (top, *top.parents)):
                report["unscanned"].append((str(top), "symlink in path"))
                continue
            is_dir = stat.S_ISDIR(top.lstat().st_mode)
        except OSError as e:
            gap(top, e)
            continue
        for path in _entries(top, lambda e: gap(e.filename, e)) if is_dir else [top]:
            try:
                _scan_file(path, report)
            except (OSError, EOFError, tarfile.TarError, lzma.LZMAError, zlib.error) as e:
                gap(path, e)
    return report


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Read-only scan for sensitive patterns.")
    p.add_argument("paths", nargs="+")
    report = scan(p.parse_args(argv).paths)
    print("patterns: " + ", ".join(PATTERNS))
    for name, hit in report["findings"]:
        print(f"FOUND {hit}: {name}")
    for name, why in report["unscanned"]:
        print(f"UNSCANNED {why}: {name}")
    print(f"{report['scanned']} files scanned, {len(report['findings'])} findings, "
          f"{len(report['unscanned'])} unscanned. A clean scan does not prove absence of secrets.")
    return 1 if report["findings"] or report["unscanned"] else 0


if __name__ == "__main__":
    sys.exit(run_cli(main))
