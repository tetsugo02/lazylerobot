"""Build or preview the documentation in every language, side by side under site/.

    uv run --only-group docs python scripts/docs.py build       # strict build
    uv run --only-group docs python scripts/docs.py serve       # build, then serve on :8000
    uv run --only-group docs python scripts/docs.py watch ja    # one language, live reload

The pictures and styles in docs/shared/ are copied into each language's directory first:
Zensical only takes files from there.
"""

from __future__ import annotations

import argparse
import functools
import http.server
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DOCS, SITE = ROOT / "docs", ROOT / "site"
LANGUAGES = {"en": "English", "ja": "日本語", "zh": "简体中文"}

# Visitors to the root land on the language their browser prefers, English otherwise.
REDIRECT = """<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>lazylerobot</title>
<script>
const language = (navigator.language || "").slice(0, 2);
location.replace((["ja", "zh"].includes(language) ? language : "en") + "/");
</script>
<noscript><meta http-equiv="refresh" content="0; url=en/"></noscript></head>
<body>{links}</body></html>
"""


def check_pages() -> None:
    """Every language must have the same pages."""
    pages = {
        language: {str(p.relative_to(DOCS / language)) for p in (DOCS / language).rglob("*.md")}
        for language in LANGUAGES
    }
    every = set().union(*pages.values())
    missing = [f"docs/{lang}/{page}" for lang in LANGUAGES for page in sorted(every - pages[lang])]
    if missing:
        sys.exit("missing translations:\n  " + "\n  ".join(missing))


def copy_shared() -> None:
    for language in LANGUAGES:
        for folder in (DOCS / "shared").iterdir():
            target = DOCS / language / folder.name
            shutil.rmtree(target, ignore_errors=True)
            shutil.copytree(folder, target)


def zensical(*arguments: str) -> None:
    subprocess.run([sys.executable, "-m", "zensical", *arguments], cwd=ROOT, check=True)


def build() -> None:
    check_pages()
    copy_shared()
    shutil.rmtree(SITE, ignore_errors=True)
    for language in LANGUAGES:
        zensical("build", "--clean", "--strict", "-f", f"zensical.{language}.yml")
    links = " / ".join(f'<a href="{code}/">{name}</a>' for code, name in LANGUAGES.items())
    (SITE / "index.html").write_text(REDIRECT.replace("{links}", links), encoding="utf-8")


def serve(port: int) -> None:
    build()
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(SITE))
    with http.server.ThreadingHTTPServer(("127.0.0.1", port), handler) as server:
        print(f"Serving http://127.0.0.1:{port}/")
        server.serve_forever()


def main() -> None:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("build")
    commands.add_parser("serve").add_argument("--port", type=int, default=8000)
    commands.add_parser("watch").add_argument("language", choices=LANGUAGES)
    options = parser.parse_args()
    if options.command == "build":
        build()
    elif options.command == "serve":
        serve(options.port)
    else:
        copy_shared()
        zensical("serve", "-f", f"zensical.{options.language}.yml")


if __name__ == "__main__":
    main()
