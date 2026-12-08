"""Turn PDF / Markdown / text files into sections, then into retrieval chunks.

Section headings are kept on every chunk so answers can cite
"Subscription Guide / Section 3" instead of just a file name.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from langchain_text_splitters import RecursiveCharacterTextSplitter
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".pdf", ".md", ".markdown", ".txt"}

_NUMBERED_HEADING = re.compile(r"^(\d{1,2})[.)]\s+([A-Z][^\n]{2,90})$")
_FOOTER = re.compile(r"^.{0,80}\bpage \d+(\s+of\s+\d+)?$", re.IGNORECASE)
_MD_HEADING = re.compile(r"^(#{1,3})\s+(.+?)\s*#*$")


class UnsupportedFile(ValueError):
    pass


@dataclass
class Section:
    num: str | None
    title: str | None
    page: int | None
    text: str


@dataclass
class Chunk:
    ord: int
    section_num: str | None
    section_title: str | None
    page: int | None
    content: str


def title_from_filename(filename: str) -> str:
    stem = Path(filename).stem
    return re.sub(r"[_-]+", " ", stem).strip() or filename


def load_sections(path: Path) -> tuple[str | None, list[Section]]:
    """Return (document title if the file declares one, sections)."""
    ext = path.suffix.lower()
    if ext == ".pdf":
        return _load_pdf(path)
    if ext in (".md", ".markdown"):
        return _load_markdown(path.read_text(encoding="utf-8", errors="replace"))
    if ext == ".txt":
        text = path.read_text(encoding="utf-8", errors="replace")
        return None, [Section(None, None, None, text)]
    raise UnsupportedFile(f"Unsupported file type '{ext}'. Use PDF, Markdown or TXT.")


def _load_pdf(path: Path) -> tuple[str | None, list[Section]]:
    reader = PdfReader(str(path))
    meta_title = (reader.metadata.title if reader.metadata else None) or None
    sections: list[Section] = []
    current = Section(None, None, 1, "")
    for page_no, page in enumerate(reader.pages, start=1):
        for raw in (page.extract_text() or "").splitlines():
            line = raw.strip()
            if not line or _FOOTER.match(line):
                continue
            if meta_title and line == meta_title:
                continue  # the title line itself
            m = _NUMBERED_HEADING.match(line)
            if m:
                if current.text.strip():
                    sections.append(current)
                current = Section(m.group(1), m.group(2).strip(), page_no, "")
                continue
            current.text += line + "\n"
    if current.text.strip():
        sections.append(current)
    return meta_title, sections


def _load_markdown(text: str) -> tuple[str | None, list[Section]]:
    doc_title: str | None = None
    sections: list[Section] = []
    current = Section(None, None, None, "")
    counter = 0
    for line in text.splitlines():
        m = _MD_HEADING.match(line.strip())
        if m:
            level, heading = len(m.group(1)), m.group(2).strip()
            if level == 1 and doc_title is None:
                doc_title = heading
                continue
            if current.text.strip():
                sections.append(current)
            counter += 1
            current = Section(str(counter), heading, None, "")
            continue
        current.text += line + "\n"
    if current.text.strip():
        sections.append(current)
    return doc_title, sections


def chunk_sections(sections: list[Section], chunk_size: int, chunk_overlap: int) -> list[Chunk]:
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        separators=["\n\n", "\n", ". ", " ", ""],
    )
    chunks: list[Chunk] = []
    for sec in sections:
        # PDF extraction breaks lines mid-sentence; re-flow them first.
        body = re.sub(r"(?<![.!?:])\n(?!\n)", " ", sec.text).strip()
        body = re.sub(r"[ \t]+", " ", body)
        for piece in splitter.split_text(body):
            piece = piece.strip()
            if piece:
                chunks.append(Chunk(len(chunks), sec.num, sec.title, sec.page, piece))
    return chunks
