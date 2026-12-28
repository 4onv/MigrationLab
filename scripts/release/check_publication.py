"""Check that every publication decision is recorded and every file it names exists.

    uv run --offline --no-sync python scripts/release/check_publication.py

Exit 0 if the record is complete, 1 if not. Read-only. Run it by hand before a release. A complete
record is not permission to publish. The required rows come from Package 4 of the open-source plan.
"""

import re
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PLAN = "docs/decisions/open-source-implementation.md"
RECORD = "docs/decisions/publication.md"
COLUMNS = ["Area", "Status", "Decision", "Date", "Files", "Evidence"]
BLANK = {"", "-", "none", "pending", "tbd", "todo", "unknown"}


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

    out = []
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
        links = [link.split("#")[0] for link in re.findall(r"\]\(([^)\s]+)\)", evidence)
                 if not re.match(r"[a-z][a-z0-9+.-]*:|#", link, re.I)]
        if not links:
            out.append(f"{area}: no relative evidence link")
        for base, names in ((root, named), (record.parent, links)):
            for name in names:
                path = (base / name).resolve()
                if not path.is_relative_to(root) or not path.is_file():
                    out.append(f"{area}: file not found in the repository: {name}")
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
