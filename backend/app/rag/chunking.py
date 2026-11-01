import re
from pathlib import Path
from pypdf import PdfReader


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


def _split_into_sentences(text: str) -> list[str]:
   
    paragraphs = re.split(r"\n\n+", text)
    sentences: list[str] = []
    for para in paragraphs:
        # Split within each paragraph on sentence-ending punctuation
        sents = re.split(r"(?<=[.!?])\s+", para)
        sentences.extend(s.strip() for s in sents if s.strip())
    return sentences


def chunk_text(
    pdf_pages: list[dict],
    document_id: str = "",
    chunk_size: int = 500,
    overlap: int = 80,
) -> list[dict]:

    chunks: list[dict] = []
    chunk_idx = 0

    for page in pdf_pages:
        text = page["text"]
        page_number = page["page_number"]

        sentences = _split_into_sentences(text)
        current_chunk: list[str] = []
        current_len = 0

        for sentence in sentences:
            sentence_len = len(sentence)

            # Flush current chunk when adding this sentence would exceed the limit
            if current_len + sentence_len > chunk_size and current_chunk:
                chunk_str = " ".join(current_chunk)
                chunk_id = f"{document_id}_{chunk_idx}" if document_id else str(chunk_idx)
                chunks.append({
                    "chunk_id": chunk_id,
                    "chunk_index": chunk_idx,
                    "page_number": page_number,
                    "text": chunk_str,
                })
                chunk_idx += 1

                # Carry forward the tail of the current chunk as overlap
                overlap_chunk: list[str] = []
                overlap_len = 0
                for prev_sent in reversed(current_chunk):
                    if overlap_len + len(prev_sent) <= overlap:
                        overlap_chunk.insert(0, prev_sent)
                        overlap_len += len(prev_sent)
                    else:
                        break

                current_chunk = overlap_chunk
                current_len = overlap_len

            current_chunk.append(sentence)
            current_len += sentence_len

        # Flush any remaining sentences for this page
        if current_chunk:
            chunk_str = " ".join(current_chunk)
            chunk_id = f"{document_id}_{chunk_idx}" if document_id else str(chunk_idx)
            chunks.append({
                "chunk_id": chunk_id,
                "chunk_index": chunk_idx,
                "page_number": page_number,
                "text": chunk_str,
            })
            chunk_idx += 1

    return chunks