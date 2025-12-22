#!/usr/bin/env python3
"""Generate the GitHub wiki `_Sidebar.md` file from the repo structure.

The script scans the repository root (current working directory by default),
collects Markdown files, and writes grouped navigation links organized by
folder. Run it any time new documentation pages are added.
"""
from __future__ import annotations

import argparse
from pathlib import Path
from typing import Iterable, List


IGNORED_FILES = {"_Sidebar.md", "_Footer.md"}
IGNORED_DIRS = {".git", "img", "__pycache__"}
NAME_OVERRIDES = {
    "sys11": "System 11",
    "sys9": "System 9",
    "wpc": "WPC",
    "home": "Home",
}


def humanize_name(name: str) -> str:
    """Turn a filename or folder name into a readable label."""
    if name.lower() in NAME_OVERRIDES:
        return NAME_OVERRIDES[name.lower()]
    parts: List[str] = []
    for chunk in name.replace("-", "_").split("_"):
        if not chunk:
            continue
        if chunk.isupper():
            parts.append(chunk)
        else:
            parts.append(chunk.capitalize())
    return " ".join(parts) or name


def markdown_files(folder: Path) -> List[Path]:
    """Return markdown files directly inside folder, filtered and sorted."""
    return sorted(
        p
        for p in folder.iterdir()
        if p.is_file()
        and p.suffix.lower() == ".md"
        and not p.name.startswith(".")
        and p.name not in IGNORED_FILES
    )


def child_dirs(folder: Path) -> Iterable[Path]:
    """Yield immediate child directories to include."""
    for child in sorted(folder.iterdir()):
        if child.is_dir() and child.name not in IGNORED_DIRS and not child.name.startswith("."):
            yield child


def format_link(root: Path, target: Path) -> str:
    """Return a GitHub wiki link line for the target file."""
    # GitHub wiki URLs ignore the directory structure and use the page title as
    # the slug, so `[[Page Name|Label]]` keeps links working regardless of
    # folders or spaces in filenames.
    page_name = target.stem
    title = humanize_name(page_name)
    return f"* [[{page_name}|{title}]]"


def build_sidebar(root: Path) -> str:
    lines: List[str] = []

    top_level_pages = markdown_files(root)
    if top_level_pages:
        lines.append("## Overview")
        lines.extend(format_link(root, page) for page in top_level_pages)
        lines.append("")

    for directory in child_dirs(root):
        md_files = markdown_files(directory)
        if not md_files:
            continue
        lines.append(f"## {humanize_name(directory.name)}")
        lines.extend(format_link(root, page) for page in md_files)
        lines.append("")

    return "\n".join(line for line in lines).strip() + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate the wiki sidebar file")
    parser.add_argument(
        "root",
        nargs="?",
        default=".",
        help="Path to the wiki repo root (defaults to current directory)",
    )
    parser.add_argument(
        "--output",
        default="_Sidebar.md",
        help="Sidebar file to write (defaults to _Sidebar.md in root)",
    )
    args = parser.parse_args()

    root = Path(args.root).resolve()
    output_path = (root / args.output).resolve()

    sidebar_content = build_sidebar(root)
    output_path.write_text(sidebar_content, encoding="utf-8")
    print(f"Wrote {output_path.relative_to(root)} with {len(sidebar_content.splitlines())} lines")


if __name__ == "__main__":
    main()
