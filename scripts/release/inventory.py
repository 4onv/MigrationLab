"""Print the Python dependency inventory as Markdown, from uv.lock and installed metadata.

    uv run --offline --no-sync python scripts/release/inventory.py

Read-only: no network, no subprocess, no file writes. Licenses are what each installed package
declares about itself, not a legal conclusion. A package that is not installed is "unknown".
"""

import re
import tomllib
from collections import deque
from importlib import metadata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROJECT = "migproto"
COPYLEFT = re.compile(r"\b(A?GPL|LGPL|MPL|EPL|CDDL|EUPL)|GNU|Mozilla", re.I)


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def cell(value: str) -> str:
    return " ".join(value.split()).replace("|", "\\|") or "-"


def reach(packages: dict, roots: list[dict]) -> dict[str, dict]:
    """Breadth-first walk. Returns name -> parents and markers, following requested extras."""
    found: dict[str, dict] = {}
    queue = deque((PROJECT, dep) for dep in roots)
    seen = set()
    while queue:
        parent, dep = queue.popleft()
        name, marker = dep["name"], dep.get("marker", "")
        entry = found.setdefault(name, {"parents": set(), "markers": set()})
        entry["parents"].add(parent)
        entry["markers"].add(marker)
        package = packages[name]
        for extra in (None, *dep.get("extra", [])):
            if (name, extra) in seen:
                continue
            seen.add((name, extra))
            deps = (package.get("dependencies", []) if extra is None
                    else package.get("optional-dependencies", {}).get(extra, []))
            queue.extend((name, child) for child in deps)
    return found


def declared(name: str) -> dict:
    try:
        meta = metadata.metadata(name)
    except metadata.PackageNotFoundError:
        return {"version": None, "license": "unknown (not installed)", "source": "-", "files": 0}
    classifiers = [c.split(" :: ")[-1] for c in meta.get_all("Classifier") or []
                   if c.startswith("License ::")]
    text = (meta.get("License") or "").strip()
    if meta.get("License-Expression"):
        value, source = meta["License-Expression"], "License-Expression"
    elif text and "\n" not in text and len(text) <= 80:
        value, source = text, "License field"
    elif classifiers:
        value, source = "; ".join(classifiers), "classifier"
    elif text:
        value, source = "unknown (long License text, read manually)", "License field"
    else:
        value, source = "unknown (none declared)", "-"
    return {"version": meta["Version"], "license": value, "source": source,
            "files": len(meta.get_all("License-File") or [])}


def main() -> None:
    lock = tomllib.loads((ROOT / "uv.lock").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    packages = {p["name"]: p for p in lock["package"]}
    if len(packages) != len(lock["package"]):
        raise SystemExit("uv.lock holds several versions of one package; this script expects one")
    root = packages[PROJECT]
    runtime_roots = root.get("dependencies", [])
    dev_roots = [d for group in root.get("dev-dependencies", {}).values() for d in group]
    runtime, dev = reach(packages, runtime_roots), reach(packages, dev_roots)
    direct = {d["name"]: "direct" for d in runtime_roots + dev_roots}

    print("| Package | Locked | Installed | Scope | Relation | Required by | Marker "
          "| Declared license | Read from | License files | Flags |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    counts = {"locked": 0, "direct": 0, "transitive": 0, "not installed": 0}
    for name in sorted(set(packages) - {PROJECT}):
        info = declared(name)
        entries = [e for e in (runtime.get(name), dev.get(name)) if e]
        parents = sorted(set().union(*(e["parents"] for e in entries)) if entries else [])
        markers = set().union(*(e["markers"] for e in entries)) if entries else set()
        # A marker matters only if every edge to the package has one.
        marker = "" if "" in markers else "; ".join(sorted(markers))
        scope = "+".join(s for s, r in (("runtime", runtime), ("dev", dev)) if name in r)
        relation = direct.get(name, "transitive")
        flags = []
        if info["version"] is None:
            flags.append("not installed")
            counts["not installed"] += 1
        elif info["version"] != packages[name]["version"]:
            flags.append("version differs from lock")
        if info["license"].startswith("unknown") and info["version"]:
            flags.append("license unknown")
        if COPYLEFT.search(info["license"]):
            flags.append("review terms")
        if info["version"] and not info["files"]:
            flags.append("no license file listed")
        if "registry" not in packages[name]["source"]:
            flags.append("not from a registry")
        counts["locked"] += 1
        counts[relation] += 1
        row = (name, packages[name]["version"], info["version"] or "no", scope or "unreachable",
               relation, ", ".join(parents), marker, info["license"], info["source"],
               str(info["files"]), ", ".join(flags))
        print("| " + " | ".join(cell(v) for v in row) + " |")

    print("\nCounts: " + ", ".join(f"{k} {v}" for k, v in counts.items()))
    print("Build requirements (not in uv.lock, no version pinned by it): "
          + ", ".join(project["build-system"]["requires"]))
    installed = {norm(d.metadata["Name"]) for d in metadata.distributions()}
    print("Installed but not locked: "
          + (", ".join(sorted(installed - set(packages))) or "none"))
    own = project["project"]
    print("Project metadata: license " + ("declared" if "license" in own else "not declared")
          + ", readme " + ("declared" if "readme" in own else "not declared")
          + ", authors " + ("declared" if "authors" in own else "not declared")
          + ", urls " + ("declared" if "urls" in own else "not declared"))


if __name__ == "__main__":
    main()
