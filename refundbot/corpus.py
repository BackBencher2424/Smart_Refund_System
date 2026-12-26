"""Load policy markdown files (with YAML front matter) and split them into section chunks."""
from __future__ import annotations

import re
from pathlib import Path

import yaml

from .schemas import Chunk

_FRONT = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.S)


def parse_markdown(path: Path) -> list[Chunk]:
    raw = path.read_text(encoding="utf-8")
    meta: dict = {}
    m = _FRONT.match(raw)
    if m:
        meta = yaml.safe_load(m.group(1)) or {}
        raw = raw[m.end():]
    doc_id = str(meta.get("doc_id", path.stem))
    retailer = str(meta.get("retailer", "General"))
    title = str(meta.get("title", path.stem))
    url = str(meta.get("source_url", ""))
    windows = {k: int(v) for k, v in (meta.get("windows") or {}).items()}

    chunks: list[Chunk] = []
    # Split on level-2 headings; each section is one retrievable chunk.
    parts = re.split(r"^##\s+", raw, flags=re.M)
    # parts[0] is the preamble before the first heading (the disclaimer) — skipped.
    for part in parts[1:]:
        lines = part.strip().splitlines()
        if not lines:
            continue
        section = lines[0].strip()
        body = "\n".join(lines[1:]).strip()
        if not body:
            continue
        chunks.append(
            Chunk(
                chunk_id=f"{doc_id}#{_slug(section)}",
                doc_id=doc_id,
                retailer=retailer,
                title=title,
                section=section,
                text=f"{retailer} — {section}: {body}",
                source_url=url,
                windows=windows,
            )
        )
    return chunks


def load_corpus(policy_dir: Path) -> list[Chunk]:
    chunks: list[Chunk] = []
    for path in sorted(Path(policy_dir).glob("*.md")):
        chunks.extend(parse_markdown(path))
    if not chunks:
        raise FileNotFoundError(f"No policy chunks found in {policy_dir}")
    return chunks


def _slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")
