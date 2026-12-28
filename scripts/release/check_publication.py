"""Check that every publication decision is recorded and every file it names exists.

    uv run --offline --no-sync python scripts/release/check_publication.py

Exit 0 if the record is complete, 1 if not. Read-only. Run it by hand before a release. A complete
record is not permission to publish. The required rows come from Package 4 of the open-source plan.

An approved Release row must name one full commit, and linked Markdown must record that commit's
fresh-clone pass, inside the linked section if the link names a heading. Only files are read, so this also works in a git archive. The commit is not
compared with HEAD: the commit that adds the evidence always comes after the one it describes.
"""

import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[2]
PLAN = "docs/release/open-source-implementation.md"
RECORD = "docs/release/publication.md"
COLUMNS = ["Area", "Status", "Decision", "Date", "Files", "Evidence"]
BLANK = {"", "-", "none", "pending", "tbd", "todo", "unknown"}
# These must exist inside the repository whatever the Files column says.
REQUIRED_FILES = [
    "LICENSE", "THIRD_PARTY_NOTICES.md", "CONTRIBUTING.md", "SECURITY.md", "CODE_OF_CONDUCT.md",
    "pyproject.toml", ".github/PULL_REQUEST_TEMPLATE.md",
    ".github/ISSUE_TEMPLATE/bug.yml", ".github/ISSUE_TEMPLATE/adapter.yml",
    ".github/ISSUE_TEMPLATE/scenario.yml",
]
RELEASE_DECISION = r"Publish commit `([0-9a-f]{40})`"
CLONE_RESULT = "Fresh-clone result:"


def table(path: Path, heading: str) -> list[list[str]]:
    """The first table after the heading, header row first and separator row dropped."""
    rows, found = [], False
    for line in path.read_text(encoding="utf-8").splitlines():
        if not found:
            found = line.startswith(heading)
        elif line.startswith("|"):
            rows.append([c.strip() for c in re.split(r"(?<!\\)\|", line.strip())[1:-1]])
        elif rows or line.startswith("#"):
            break
    if len(rows) < 3:
        raise ValueError(f"{path.name}: no table with rows under {heading!r}")
    return [rows[0], *rows[2:]]


def blank(value: str) -> bool:
    return value.strip("*_` .").lower() in BLANK


def is_date(value: str) -> bool:
    try:
        return date.fromisoformat(value).isoformat() == value
    except ValueError:
        return False


def prose(path: Path) -> list[str]:
    """Markdown lines outside comments and fenced code, so an example is never read as evidence."""
    text = path.read_text(encoding="utf-8", errors="replace")
    lines, fence = [], ""
    for line in re.sub(r"<!--.*?-->", "", text, flags=re.S).splitlines():
        mark = re.match(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if fence:
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = ""
        elif mark:
            fence = mark[1]
        else:
            lines.append(line)
    return lines


def sections(path: Path) -> dict[str, list[str]]:
    """Prose under each # heading, by GitHub-style anchor, up to the next same or higher heading."""
    found, current = {}, []  # current: (level, lines) of the heading being read and its parents
    for line in prose(path):
        heading = re.match(r" {0,3}(#{1,6})\s+(.*?)(?:\s+#+)?\s*$", line)
        if heading:
            text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", heading[2])
            slug = anchor = re.sub(r"[^\w\- ]", "", text.lower()).replace(" ", "-")
            repeat = 0
            while anchor in found:
                repeat += 1
                anchor = f"{slug}-{repeat}"
            found[anchor] = []
            level = len(heading[1])
            current = [item for item in current if item[0] < level] + [(level, found[anchor])]
        for _, lines in current:
            lines.append(line)
    return found


def inside(root: Path, path: Path) -> bool:
    """Whether path is a file in the resolved root, after following symlinks."""
    path = path.resolve()
    return path.is_relative_to(root) and path.is_file()


def release_problems(decision: str, evidence: list[str]) -> list[str]:
    """Why an approved Release row does not name a commit with a recorded fresh-clone pass."""
    match = re.fullmatch(RELEASE_DECISION, decision)
    if not match:
        return ["Release: decision must be exactly: Publish commit `<full 40-character lowercase hash>`"]
    commit = match[1]
    results = {line.rstrip() for line in evidence
               if CLONE_RESULT.lower() in line.lower() and commit in line}
    if not results:
        return [f"Release: no fresh-clone result for {commit} in the linked Markdown"]
    if results != {f"{CLONE_RESULT} PASS for commit `{commit}`"}:
        return [f"Release: fresh-clone result for {commit} is not an exact PASS line, or conflicts"]
    return []


def problems(root: Path = ROOT) -> list[str]:
    """One line for each reason the record is incomplete."""
    root = root.resolve()
    record = root / RECORD
    try:
        required = [row[0] for row in table(root / PLAN, "## Package 4")[1:]]
        header, *rows = table(record, "# ")
    except (OSError, ValueError) as exc:
        return [str(exc)]
    if header != COLUMNS:
        return [f"{record.name}: columns must be {', '.join(COLUMNS)}"]

    out = [f"Required file not found: {name}" for name in REQUIRED_FILES
           if not inside(root, root / name)]
    areas = [row[0] for row in rows]
    for area in dict.fromkeys(required + areas):
        if areas.count(area) != 1 or area not in required:
            out.append(f"{area}: {areas.count(area)} rows in the record, "
                       f"{required.count(area)} in the plan")
    for row in rows:
        area = row[0]
        if len(row) != len(COLUMNS):
            out.append(f"{area}: {len(row)} cells, expected {len(COLUMNS)}")
            continue
        _, status, decision, day, files, evidence = row
        if status != "Approved":
            out.append(f"{area}: status is {status or 'blank'}, not Approved")
        if blank(decision):
            out.append(f"{area}: no decision")
        if not is_date(day):
            out.append(f"{area}: no valid date (YYYY-MM-DD)")
        named = re.findall(r"`([^`]+)`", files)
        if not named and files != "None":
            out.append(f"{area}: name files in backticks, or write None")
        links = [link.partition("#")[::2] for link in re.findall(r"\]\(([^)\s]+)\)", evidence)
                 if not re.match(r"[a-z][a-z0-9+.-]*:", link, re.I)]
        if not any(name for name, _ in links):
            out.append(f"{area}: no relative evidence link")
        for name in named:
            if not inside(root, root / name):
                out.append(f"{area}: file not found in the repository: {name}")
        linked = []  # only the linked section, or the whole file if the link names no heading
        for name, fragment in links:
            path = (record.parent / name).resolve() if name else record
            if not inside(root, path):
                out.append(f"{area}: file not found in the repository: {name}")
            elif path.suffix.lower() == ".md":
                lines = sections(path).get(unquote(fragment)) if fragment else prose(path)
                if lines is None:
                    out.append(f"{area}: heading not found: {name}#{fragment}")
                elif path != record:  # the record cannot be its own fresh-clone evidence
                    linked += lines
        if area == "Release" and status == "Approved":
            out += release_problems(decision, linked)
    return out


def main(root: Path = ROOT) -> int:
    found = problems(root)
    for line in found:
        print(f"OPEN  {line}")
    print(f"Not ready: {len(found)} open items." if found else "The publication record is complete.")
    print("This check does not authorize publication.")
    return bool(found)


if __name__ == "__main__":
    sys.exit(main())
