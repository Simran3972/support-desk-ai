"""Load and split Markdown policy documents into deterministic, heading-aware chunks."""
import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

POLICY_FILE = Path(__file__).resolve().parent.parent / "policy" / "return_policy.md"
_SECTION_RE = re.compile(r"^##\s+(.+?)\s*$", re.MULTILINE)


class PolicyDocumentError(Exception):
    """A policy document could not be read or processed safely."""


@dataclass(frozen=True)
class PolicyDocument:
    source: str
    text: str
    content_hash: str


@dataclass(frozen=True)
class PolicyChunk:
    id: str
    text: str
    source: str
    section_title: str
    chunk_index: int
    content_hash: str
    document_hash: str

    def metadata(self) -> dict:
        return {
            "source": self.source,
            "section_title": self.section_title,
            "chunk_index": self.chunk_index,
            "content_hash": self.content_hash,
            "document_hash": self.document_hash,
        }


def load_policy_document(path: str | Path = POLICY_FILE) -> PolicyDocument:
    source_path = Path(path)
    try:
        text = source_path.read_text(encoding="utf-8")
    except OSError:
        raise PolicyDocumentError(f"Could not read policy document '{source_path.name}'.") from None
    return PolicyDocument(
        source=source_path.name,
        text=text,
        content_hash=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def _sections(text: str) -> list[tuple[str, str]]:
    matches = list(_SECTION_RE.finditer(text))
    if not matches:
        title = re.sub(r"^#\s+.*?$", "", text, count=1, flags=re.MULTILINE).strip()
        return [("Policy", title)] if title else []

    sections = []
    preamble = text[:matches[0].start()]
    preamble = re.sub(r"^#\s+.*?$", "", preamble, count=1, flags=re.MULTILINE).strip()
    if preamble:
        sections.append(("Overview", preamble))
    for index, match in enumerate(matches):
        body_start = match.end()
        body_end = matches[index + 1].start() if index + 1 < len(matches) else len(text)
        body = text[body_start:body_end].strip()
        if body:
            sections.append((match.group(1).strip(), body))
    return sections


def _split_long_sentence(sentence: str, limit: int) -> list[str]:
    words = sentence.split()
    pieces: list[str] = []
    current = ""
    for word in words:
        while len(word) > limit:
            if current:
                pieces.append(current)
                current = ""
            pieces.append(word[:limit])
            word = word[limit:]
        candidate = f"{current} {word}".strip()
        if len(candidate) > limit and current:
            pieces.append(current)
            current = word
        else:
            current = candidate
    if current:
        pieces.append(current)
    return pieces


def _sentences(text: str, limit: int) -> list[str]:
    normalized = re.sub(r"\s+", " ", text).strip()
    if not normalized:
        return []
    sentences = re.findall(r".+?(?:[.!?](?=\s|$)|$)", normalized)
    result: list[str] = []
    for sentence in sentences:
        sentence = sentence.strip()
        if not sentence:
            continue
        result.extend(_split_long_sentence(sentence, limit) if len(sentence) > limit else [sentence])
    return result


def _overlap_suffix(text: str, overlap: int) -> str:
    if overlap <= 0 or len(text) <= overlap:
        return text if overlap > 0 else ""
    start = len(text) - overlap
    boundary = text.find(" ", start)
    if boundary < 0:
        boundary = text.rfind(" ", 0, start)
    return text[boundary + 1:].strip() if boundary >= 0 else text[start:].strip()


def _chunk_section(body: str, limit: int, overlap: int) -> list[str]:
    chunks: list[str] = []
    current = ""
    for sentence in _sentences(body, limit):
        candidate = f"{current} {sentence}".strip()
        if current and len(candidate) > limit:
            chunks.append(current)
            suffix = _overlap_suffix(current, overlap)
            current = f"{suffix} {sentence}".strip()
            if len(current) > limit:
                chunks.extend(_split_long_sentence(current, limit))
                current = ""
        else:
            current = candidate
    if current:
        chunks.append(current)
    return chunks


def chunk_policy_document(
    document: PolicyDocument,
    *,
    chunk_size: int = 600,
    chunk_overlap: int = 90,
) -> list[PolicyChunk]:
    if chunk_size < 1:
        raise ValueError("chunk_size must be positive")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be non-negative and smaller than chunk_size")

    chunks: list[PolicyChunk] = []
    for section_title, body in _sections(document.text):
        prefix = f"Section: {section_title}\n\n"
        body_limit = max(40, chunk_size - len(prefix))
        for index, section_text in enumerate(_chunk_section(body, body_limit, chunk_overlap)):
            text = prefix + section_text
            content_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()
            stable_seed = f"{document.source}\0{section_title.casefold()}\0{index}\0{content_hash}"
            chunk_id = hashlib.sha256(stable_seed.encode("utf-8")).hexdigest()
            chunks.append(PolicyChunk(
                id=chunk_id,
                text=text,
                source=document.source,
                section_title=section_title,
                chunk_index=index,
                content_hash=content_hash,
                document_hash=document.content_hash,
            ))
    return chunks
