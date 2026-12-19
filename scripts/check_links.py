"""Check relative inline file links in tracked Markdown from the repository root."""
import posixpath
import re
import subprocess
from pathlib import Path
from urllib.parse import unquote, urlsplit


def main():
    paths = subprocess.check_output(["git", "ls-files", "-z"]).decode().split("\0")
    tracked = set(filter(None, paths))
    count = 0
    missing = []
    for name in sorted(tracked):
        if not name.endswith(".md"):
            continue
        for target in re.findall(r"\]\(([^)\s]+)\)", Path(name).read_text(encoding="utf-8")):
            url = urlsplit(target)
            if url.scheme or url.netloc or not url.path:
                continue
            count += 1
            path = posixpath.normpath(posixpath.join(posixpath.dirname(name), unquote(url.path)))
            if path not in tracked or not Path(path).is_file():
                missing.append(f"{name} -> {path}")
    print(f"Relative links checked {count}, missing {len(missing)}")
    for problem in missing:
        print(problem)
    return 1 if missing or not count else 0


if __name__ == "__main__":
    raise SystemExit(main())
