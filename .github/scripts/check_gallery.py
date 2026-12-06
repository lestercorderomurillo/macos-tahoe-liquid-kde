"""Check local documentation links and reject newly orphaned capture files in Git."""

import argparse
import posixpath
from pathlib import PurePosixPath
import re
import subprocess


def git(*args):
    return subprocess.check_output(["git", *args])


def inventory(ref):
    files = set(git("ls-tree", "-rz", "--name-only", ref).decode().strip("\0").split("\0"))
    captures = {p for p in files if p.startswith(("src/screenshots/", "docs/evidence/"))
                and PurePosixPath(p).suffix.lower() in {".webp", ".png", ".gif", ".jpg", ".jpeg", ".mp4"}}
    reachable = set()
    missing = set()
    documents = [p for p in files if p.endswith(".md")]
    evidence = {p for p in files if p.startswith(("src/screenshots/", "docs/evidence/")) and p.endswith(".json")}
    pending = {"src/screenshots/readme-capture.json"} & files
    for path in documents:
        content = git("show", ref + ":" + path).decode()
        for target in re.findall(r'(?:\]\(|(?:src|href)=")([^\s)"#?]+)', content):
            link = posixpath.normpath(posixpath.join(posixpath.dirname(path), target))
            if not link.startswith(("src/screenshots/", "docs/evidence/")):
                continue
            if link not in files:
                missing.add(f"{path} -> {link}")
            reachable.add(link)
    # These sources and capture ledgers are used by tools outside Markdown.
    pending.update(p for p in files if p == "src/installer/assets/sources.json"
                   or p.startswith("src/screenshots/vm/") and p.endswith("/report.json"))
    pending.update(reachable & evidence)
    visited = set()
    while pending:
        path = pending.pop()
        if path in visited:
            continue
        visited.add(path)
        ledger = git("show", ref + ":" + path)
        for candidate in captures | evidence:
            if candidate in reachable:
                continue
            # The root export gallery is driven by documentation references.
            if PurePosixPath(candidate).parent == PurePosixPath("src/screenshots"):
                continue
            if PurePosixPath(candidate).name.encode() in ledger:
                reachable.add(candidate)
                if candidate in evidence:
                    pending.add(candidate)
    return captures - reachable, missing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base")
    parser.add_argument("head", nargs="?", default="HEAD")
    args = parser.parse_args()
    old, _ = inventory(args.base)
    new, missing = inventory(args.head)
    errors = sorted(missing | (new - old))
    if errors:
        raise SystemExit("Broken links or unused gallery files:\n" + "\n".join(errors))


if __name__ == "__main__":
    main()
