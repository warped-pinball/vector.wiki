#!/usr/bin/env python3
"""Generate PDF copies of wiki markdown pages using pandoc."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Iterable, List, Sequence, Set
from urllib.parse import quote

BUTTON_BLOCK_START = "<!-- pdf-download-button:start -->"
BUTTON_BLOCK_END = "<!-- pdf-download-button:end -->"
BUTTON_LABEL = "Download this page as a PDF"
BUTTON_STYLE = (
    "display:inline-block;padding:0.45rem 1.1rem;background:#1f4ed8;color:#fff;"
    "text-decoration:none;border-radius:999px;font-weight:600;"
)
RAW_BASE_TEMPLATE = "https://raw.githubusercontent.com/wiki/{owner}/{repo}"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert wiki markdown files into PDFs using pandoc"
    )
    parser.add_argument(
        "paths",
        nargs="*",
        help="Optional markdown files or directories to convert. Defaults to the entire wiki.",
    )
    parser.add_argument(
        "--root",
        default=".",
        help="Wiki root directory (defaults to current working directory)",
    )
    parser.add_argument(
        "--output-dir",
        default="wiki-pdf",
        help="Directory (relative to the wiki root) where PDFs will be written",
    )
    parser.add_argument(
        "--resource-path",
        default=None,
        help="Optional path for resolving images/resources (defaults to the wiki root)",
    )
    return parser.parse_args()


def ensure_tool(name: str) -> None:
    if shutil.which(name) is None:
        sys.exit(f"Required executable '{name}' was not found on PATH. Install it and retry.")


def resolve_base_path(path: str | Path, root: Path) -> Path:
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = (root / candidate).resolve()
    else:
        candidate = candidate.resolve()
    return candidate


def expand_requested_paths(raw_paths: Sequence[str], root: Path) -> Iterable[Path]:
    if not raw_paths:
        yield from root.rglob("*.md")
        return

    for raw in raw_paths:
        candidate = resolve_base_path(raw, root)
        if not candidate.exists():
            print(f"Skipping missing path: {raw}", file=sys.stderr)
            continue
        if candidate.is_dir():
            yield from candidate.rglob("*.md")
        else:
            yield candidate


def should_include(path: Path, root: Path) -> bool:
    if not path.is_file() or path.suffix.lower() != ".md":
        return False
    if path.name.startswith("_"):
        return False
    try:
        relative = path.relative_to(root)
    except ValueError:
        return False
    return ".git" not in relative.parts


def collect_markdown_targets(requested: Sequence[str], root: Path) -> List[Path]:
    seen: Set[Path] = set()
    targets: List[Path] = []
    for candidate in expand_requested_paths(requested, root):
        resolved = candidate.resolve()
        if resolved in seen:
            continue
        seen.add(resolved)
        if should_include(resolved, root):
            targets.append(resolved)
        else:
            print(f"Skipping special or unsupported file: {resolved}")
    return sorted(targets)


def pretty_relative(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def render_pdf_button_block(href: str) -> str:
    button_html = (
        f'<a class="pdf-download-button" href="{href}" style="{BUTTON_STYLE}">' 
        f"{BUTTON_LABEL}</a>"
    )
    return f"{BUTTON_BLOCK_START}\n{button_html}\n{BUTTON_BLOCK_END}\n\n"


def ensure_pdf_button(markdown_path: Path, href: str) -> None:
    text = markdown_path.read_text(encoding="utf-8")
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    body = text[1:] if bom else text
    new_block = render_pdf_button_block(href)
    pattern = re.compile(
        rf"{re.escape(BUTTON_BLOCK_START)}.*?{re.escape(BUTTON_BLOCK_END)}\s*",
        flags=re.DOTALL,
    )
    if pattern.search(body):
        updated_body = pattern.sub(new_block, body, count=1)
    else:
        updated_body = new_block + body.lstrip("\n")
    new_text = bom + updated_body
    if new_text != text:
        markdown_path.write_text(new_text, encoding="utf-8")


def pdf_path_for_markdown(markdown_path: Path, root: Path, output_dir: Path) -> Path:
    relative = markdown_path.relative_to(root)
    return (output_dir / relative).with_suffix(".pdf")


def encode_relative_path_component(segment: str) -> str:
    return segment if segment == ".." else quote(segment)


def encode_path(relative_path: Path) -> str:
    return "/".join(quote(part) for part in relative_path.parts)


def markdown_relative_href(
    markdown_path: Path,
    target: Path,
    root: Path,
    raw_base: str | None,
) -> str:
    if raw_base:
        try:
            relative_target = target.relative_to(root)
        except ValueError:
            pass
        else:
            return f"{raw_base}/{encode_path(relative_target)}"

    rel = Path(os.path.relpath(target, markdown_path.parent))
    parts: List[str] = []
    for segment in rel.parts:
        if segment == ".":
            continue
        parts.append(encode_relative_path_component(segment))
    href = "/".join(parts)
    return href or "."


def detect_repo_slug(root: Path) -> tuple[str, str] | None:
    try:
        result = subprocess.run(
            ["git", "-C", str(root), "config", "--get", "remote.origin.url"],
            capture_output=True,
            text=True,
            check=True,
        )
    except (FileNotFoundError, subprocess.CalledProcessError):
        return None

    remote = result.stdout.strip()
    if not remote:
        return None

    if remote.startswith("git@") and ":" in remote:
        _, remainder = remote.split(":", 1)
    else:
        remainder = remote.split("github.com/", 1)[-1]

    remainder = remainder.rstrip("/")
    if remainder.endswith(".git"):
        remainder = remainder[:-4]
    if remainder.endswith(".wiki"):
        remainder = remainder[:-5]

    if remainder.count("/") != 1:
        return None

    owner, repo = remainder.split("/", 1)
    owner = owner.strip()
    repo = repo.strip()
    if not owner or not repo:
        return None
    return owner, repo


def raw_base_from_slug(slug: tuple[str, str] | None) -> str | None:
    if not slug:
        return None
    owner, repo = slug
    return RAW_BASE_TEMPLATE.format(owner=owner, repo=repo)


def convert_markdown_to_pdf(markdown_path: Path, pdf_path: Path, resource_path: Path) -> None:
    title = markdown_path.stem
    cmd = [
        "pandoc",
        "--from=gfm",
        "--to=html",
        "--standalone",
        "--resource-path",
        str(resource_path),
        "--metadata",
        f"title={title}",
        "--output",
        str(pdf_path),
        str(markdown_path),
    ]
    subprocess.run(cmd, check=True)


def main() -> int:
    args = parse_args()
    root = Path(args.root).resolve()
    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = (root / output_dir).resolve()
    resource_path = (
        Path(args.resource_path).resolve() if args.resource_path else root
    )

    ensure_tool("pandoc")
    ensure_tool("wkhtmltopdf")

    slug = detect_repo_slug(root)
    raw_base = raw_base_from_slug(slug)

    targets = collect_markdown_targets(args.paths, root)
    if not targets:
        print("No markdown files to convert.")
        return 0

    output_dir.mkdir(parents=True, exist_ok=True)

    for markdown_file in targets:
        pdf_path = pdf_path_for_markdown(markdown_file, root, output_dir)
        pdf_path.parent.mkdir(parents=True, exist_ok=True)
        convert_markdown_to_pdf(markdown_file, pdf_path, resource_path)
        href = markdown_relative_href(markdown_file, pdf_path, root, raw_base)
        ensure_pdf_button(markdown_file, href)
        print(f"Generated: {pretty_relative(pdf_path, root)}")

    print(f"Generated {len(targets)} PDF(s) in {pretty_relative(output_dir, root)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
