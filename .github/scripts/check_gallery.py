"""Check local documentation links and reject newly orphaned capture files in Git."""

import argparse
import json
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
    manifest = json.loads(git("show", args.head + ":src/screenshots/readme-capture.json"))
    dock = "src/screenshots/" + manifest["dock_settings_animation"]["path"]
    files = git("ls-tree", "-r", "--name-only", args.head).decode().splitlines()
    covers = [p for p in files if re.fullmatch(
        r"src/screenshots/previews/golden-gate-iridescence-appearance-[a-f0-9]{12}\.(?:webp|gif)", p)]
    if len(covers) != 1 or dock not in files:
        raise SystemExit("Missing Iridescence cover or Dock animation")
    update = "src/screenshots/previews/software-update-1b8584e1bfbd.png"
    previews_expected = [covers[0], dock, update]
    allowed = set(previews_expected) | {"src/screenshots/banner.png", "src/screenshots/banner_v3.png"}
    for path in files:
        if path.startswith(("src/screenshots/", "docs/evidence/", "tests/native/status-icons/")):
            if (PurePosixPath(path).suffix.lower() in {".webp", ".gif", ".jpg", ".jpeg", ".png", ".mp4"}
                    and path not in allowed):
                missing.add("Unexpected public capture: " + path)
        if re.fullmatch(r"README(?:\.[\w-]+)?\.md", path):
            previews = re.findall(r'(?:<img\b[^>]*\bsrc="|!\[[^\]\n]*\]\()(src/screenshots/previews/[^")\s]+)',
                                  git("show", args.head + ":" + path).decode())
            if previews != previews_expected:
                missing.add("Unexpected README gallery: " + path)
    errors = sorted(missing | (new - old))
    if errors:
        raise SystemExit("Broken links or unused gallery files:\n" + "\n".join(errors))


if __name__ == "__main__":
    main()
