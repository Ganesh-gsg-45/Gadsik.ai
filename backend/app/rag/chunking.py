import re
from pathlib import Path
from pypdf import PdfReader

# all-MiniLM-L6-v2 has a hard 256-wordpiece token limit.
# Using a conservative character/word cap prevents silent embedding truncation.
_DEFAULT_CHUNK_SIZE = 900
_DEFAULT_OVERLAP = 140
_MAX_CHUNK_WORDS = 180


def extract_text_from_pdf(pdf_path: str) -> list[dict]:

    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF file not found at: {pdf_path}")

    reader = PdfReader(str(path))
    extracted_pages = []

    for page_idx, page in enumerate(reader.pages):
        raw_text = page.extract_text() or ""

        # Normalize horizontal whitespace only — keep newlines intact
        cleaned = re.sub(r"[ \t]+", " ", raw_text)
        # Collapse 3+ newlines → two (one blank line = paragraph boundary)
        cleaned = re.sub(r"\n{3,}", "\n\n", cleaned).strip()

        if cleaned:
            extracted_pages.append({
                "page_number": page_idx + 1,
                "text": cleaned,
            })

    return extracted_pages


_FENCE_RE = re.compile(r"(```[^\n]*\n[\s\S]*?```)", re.MULTILINE)


def _is_markdown_table(block: str) -> bool:
    return (
        block.startswith("[Structured Table")
        or (block.count("\n|") >= 1 and "|" in block)
    )


def _split_oversized_table(
    table_block: str,
    max_chars: int,
    max_words: int = _MAX_CHUNK_WORDS,
) -> list[str]:
    """
    Splits a large Markdown table at row boundaries while repeating the
    title/header/separator rows in every emitted chunk so each chunk stays
    self-contained and within the embedding model's token limit.
    """
    lines = table_block.splitlines()
    if len(lines) <= 3:
        return [table_block]

    # Identify optional "[Structured Table ...]:" prefix + header + separator
    header_end = 0
    for i, line in enumerate(lines[:5]):
        stripped = line.strip()
        if stripped.startswith("|") and set(stripped.replace("|", "").replace("-", "").replace(":", "").strip()) == set():
            header_end = i + 1
            break
    if header_end == 0:
        header_end = min(2, len(lines))

    header_lines = lines[:header_end]
    body_lines = lines[header_end:]
    header_text = "\n".join(header_lines)
    header_words = len(header_text.split())

    parts: list[str] = []
    current_rows: list[str] = []
    current_len = len(header_text)
    current_words = header_words

    for row in body_lines:
        row_len = len(row) + 1
        row_words = len(row.split())
        if current_rows and (
            current_len + row_len > max_chars
            or current_words + row_words > max_words
        ):
            parts.append(header_text + "\n" + "\n".join(current_rows))
            current_rows = []
            current_len = len(header_text)
            current_words = header_words
        current_rows.append(row)
        current_len += row_len
        current_words += row_words

    if current_rows:
        parts.append(header_text + "\n" + "\n".join(current_rows))

    return parts


def _split_oversized_code_block(
    code_block: str,
    max_chars: int,
    max_words: int = _MAX_CHUNK_WORDS,
) -> list[str]:
    """
    Splits a large fenced code block on line boundaries while keeping every
    sub-chunk wrapped in matching opening/closing code fences.
    """
    lines = code_block.splitlines()
    if len(lines) < 3 or not lines[0].startswith("```"):
        return [code_block]

    opening = lines[0]
    closing = "```"
    body_lines = lines[1:-1] if lines[-1].strip().startswith("```") else lines[1:]

    wrapper_len = len(opening) + len(closing) + 2
    wrapper_words = len(opening.split()) + len(closing.split())
    budget = max(200, max_chars - wrapper_len)
    word_budget = max(40, max_words - wrapper_words)

    parts: list[str] = []
    current_lines: list[str] = []
    current_len = 0
    current_words = 0

    for line in body_lines:
        line_len = len(line) + 1
        line_words = len(line.split())
        if current_lines and (
            current_len + line_len > budget
            or current_words + line_words > word_budget
        ):
            parts.append(f"{opening}\n" + "\n".join(current_lines) + f"\n{closing}")
            current_lines = []
            current_len = 0
            current_words = 0
        current_lines.append(line)
        current_len += line_len
        current_words += line_words

    if current_lines:
        parts.append(f"{opening}\n" + "\n".join(current_lines) + f"\n{closing}")

    return parts


def _split_oversized_text(text: str, max_chars: int, max_words: int = _MAX_CHUNK_WORDS) -> list[str]:
    """Hard-wraps any remaining oversized prose block by word boundary."""
    words = text.split()
    if len(text) <= max_chars and len(words) <= max_words:
        return [text]

    parts: list[str] = []
    buf: list[str] = []
    buf_len = 0
    for w in words:
        w_len = len(w) + (1 if buf else 0)
        if buf and (buf_len + w_len > max_chars or len(buf) >= max_words):
            parts.append(" ".join(buf))
            buf = []
            buf_len = 0
        buf.append(w)
        buf_len += w_len
    if buf:
        parts.append(" ".join(buf))
    return parts


def _split_into_blocks(text: str, chunk_size: int = _DEFAULT_CHUNK_SIZE) -> list[str]:
    """
    Extracts fenced code blocks first (preserving internal blank lines),
    keeps Markdown tables intact (splitting oversized tables by row with
    repeated headers), and splits normal prose on sentence boundaries.
    """
    blocks: list[str] = []

    # Step 1: Single-pass extraction of fenced code blocks before paragraph splitting
    segments = _FENCE_RE.split(text)
    for seg in segments:
        stripped = seg.strip()
        if not stripped:
            continue

        if stripped.startswith("```") and stripped.endswith("```"):
            if len(stripped) > chunk_size or len(stripped.split()) > _MAX_CHUNK_WORDS:
                blocks.extend(_split_oversized_code_block(stripped, chunk_size))
            else:
                blocks.append(stripped)
            continue

        # Step 2: Split non-code segment into paragraphs
        paragraphs = re.split(r"\n\n+", seg)
        for para in paragraphs:
            p = para.strip()
            if not p:
                continue

            if _is_markdown_table(p):
                if len(p) > chunk_size or len(p.split()) > _MAX_CHUNK_WORDS:
                    blocks.extend(_split_oversized_table(p, chunk_size))
                else:
                    blocks.append(p)
                continue

            # Split normal prose paragraphs on sentence-ending punctuation
            sents = re.split(r"(?<=[.!?])\s+", p)
            for s in sents:
                s_clean = s.strip()
                if not s_clean:
                    continue
                if len(s_clean) > chunk_size or len(s_clean.split()) > _MAX_CHUNK_WORDS:
                    blocks.extend(_split_oversized_text(s_clean, chunk_size))
                else:
                    blocks.append(s_clean)

    return blocks


def chunk_text(
    pdf_pages: list[dict],
    document_id: str = "",
    chunk_size: int = _DEFAULT_CHUNK_SIZE,
    overlap: int = _DEFAULT_OVERLAP,
) -> list[dict]:

    chunks: list[dict] = []
    chunk_idx = 0

    for page in pdf_pages:
        text = page["text"]
        page_number = page["page_number"]
        page_flags = {
            "has_images": bool(page.get("has_images", False)),
            "has_tables": bool(page.get("has_tables", False)),
            "is_ocr": bool(page.get("is_ocr", False)),
        }

        blocks = _split_into_blocks(text, chunk_size=chunk_size)
        current_chunk: list[str] = []
        current_len = 0
        current_words = 0

        for block in blocks:
            sep_len = 1 if current_chunk else 0
            block_len = len(block)
            block_words = len(block.split())

            # Flush when adding this block would exceed character OR word-count budget
            if current_chunk and (
                current_len + sep_len + block_len > chunk_size
                or current_words + block_words > _MAX_CHUNK_WORDS
            ):
                chunk_str = "\n".join(current_chunk)
                chunk_id = f"{document_id}_{chunk_idx}" if document_id else str(chunk_idx)
                chunks.append({
                    "chunk_id": chunk_id,
                    "chunk_index": chunk_idx,
                    "page_number": page_number,
                    "text": chunk_str,
                    **page_flags,
                })
                chunk_idx += 1

                # Do not carry oversized tables/code blocks across into overlap
                overlap_chunk: list[str] = []
                overlap_len = 0
                overlap_words = 0
                for prev_block in reversed(current_chunk):
                    if prev_block.startswith("```") or _is_markdown_table(prev_block):
                        break
                    prev_words = len(prev_block.split())
                    if (
                        overlap_len + len(prev_block) + (1 if overlap_chunk else 0) <= overlap
                        and overlap_words + prev_words <= 40
                    ):
                        overlap_chunk.insert(0, prev_block)
                        overlap_len += len(prev_block) + (1 if len(overlap_chunk) > 1 else 0)
                        overlap_words += prev_words
                    else:
                        break

                current_chunk = overlap_chunk
                current_len = overlap_len
                current_words = overlap_words
                sep_len = 1 if current_chunk else 0

            current_chunk.append(block)
            current_len += sep_len + block_len
            current_words += block_words

        # Flush any remaining blocks for this page
        if current_chunk:
            chunk_str = "\n".join(current_chunk)
            chunk_id = f"{document_id}_{chunk_idx}" if document_id else str(chunk_idx)
            chunks.append({
                "chunk_id": chunk_id,
                "chunk_index": chunk_idx,
                "page_number": page_number,
                "text": chunk_str,
                **page_flags,
            })
            chunk_idx += 1

    return chunks