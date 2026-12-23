import base64
import io
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import fitz  # PyMuPDF
import pandas as pd
from PIL import Image
from google import genai
from google.genai import types
from langchain_core.messages import HumanMessage
from langchain_groq import ChatGroq

from ..config import settings

logger = logging.getLogger(__name__)

# Filter out tiny decorative icons / bullet graphics
MIN_IMAGE_WIDTH = 120
MIN_IMAGE_HEIGHT = 120
MAX_IMAGES_PER_PDF = 12
MAX_IMAGE_DIM = 1024

# OCR fallback for scanned / handwritten PDF pages
MIN_TEXT_CHARS_FOR_OCR = 40
MAX_OCR_PAGES = 15
OCR_RENDER_DPI = 150

# Adaptive fast-ingest threshold: PDFs larger than this skip slow upfront
# table scanning and upfront VLM calls, tagging pages with `has_images` so
# Stage 4 Conditional Visual RAG renders cited pages on demand instead.
FAST_MODE_PAGE_THRESHOLD = 40
VLM_MAX_WORKERS = 4

_gemini_client = None


def _get_gemini_client():
    """Lazily creates and reuses a singleton Gemini client across all images/pages."""
    global _gemini_client
    if _gemini_client is None and getattr(settings, "GEMINI_API_KEY", None):
        _gemini_client = genai.Client(api_key=settings.GEMINI_API_KEY)
    return _gemini_client


def _resize_and_encode_image(image_bytes: bytes) -> tuple[str, bytes] | None:
    """
    Validates, resizes (via Pillow), and Base64-encodes an extracted PDF image.
    Returns (base64_str, jpeg_bytes) or None if the image is too small/corrupt.
    """
    try:
        img = Image.open(io.BytesIO(image_bytes))
        w, h = img.size
        if w < MIN_IMAGE_WIDTH or h < MIN_IMAGE_HEIGHT:
            return None

        # Convert RGBA/P/CMYK to RGB for consistent JPEG encoding
        if img.mode not in ("RGB", "L"):
            img = img.convert("RGB")
        elif img.mode == "L":
            img = img.convert("RGB")

        # Downscale large images to keep VLM latency & payload small
        if max(w, h) > MAX_IMAGE_DIM:
            img.thumbnail((MAX_IMAGE_DIM, MAX_IMAGE_DIM), Image.Resampling.LANCZOS)

        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        jpeg_bytes = buf.getvalue()
        b64_str = base64.b64encode(jpeg_bytes).decode("utf-8")
        return b64_str, jpeg_bytes
    except Exception as e:
        logger.debug("[Multimodal] Skipping unreadable image: %s", e)
        return None


def summarize_image_with_vlm(b64_str: str, jpeg_bytes: bytes, page_number: int) -> str:
    """
    Uses Gemini 2.5 Flash Vision (reusing singleton client) to summarize charts,
    diagrams, and figures directly — avoids slow failing Groq VLM probes on
    every image during PDF ingestion. Falls back to Groq only if Gemini is absent.
    """
    prompt_text = (
        f"This image was extracted from Page {page_number} of a PDF document. "
        "Describe what it shows in clear, factual detail. If it is a chart, graph, "
        "diagram, or table, extract key labels, trends, numbers, and relationships. "
        "If it is purely a decorative logo or blank graphic, reply with 'DECORATIVE'."
    )

    # 1. Primary: Gemini Vision (fast singleton client)
    client = _get_gemini_client()
    if client is not None:
        try:
            resp = client.models.generate_content(
                model=settings.VISION_MODEL,
                contents=[
                    types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
                    prompt_text,
                ],
            )
            text = (resp.text or "").strip()
            return "" if (not text or text.upper().startswith("DECORATIVE")) else text
        except Exception as e:
            logger.warning("[Multimodal] Gemini Vision failed on page %d: %s", page_number, e)

    # 2. Fallback: Groq VLM via LangChain only if Gemini is unavailable
    if getattr(settings, "GROQ_API_KEY", None):
        try:
            vlm = ChatGroq(
                api_key=settings.GROQ_API_KEY,
                model=settings.GROQ_VISION_MODEL,
                temperature=0.2,
                max_tokens=400,
                timeout=15,
            )
            msg = HumanMessage(
                content=[
                    {"type": "text", "text": prompt_text},
                    {
                        "type": "image_url",
                        "image_url": {"url": f"data:image/jpeg;base64,{b64_str}"},
                    },
                ]
            )
            resp = vlm.invoke([msg])
            text = (resp.content or "").strip()
            if text:
                return "" if text.upper().startswith("DECORATIVE") else text
        except Exception as e:
            logger.debug("[Multimodal] Groq VLM unavailable (%s).", e)

    return ""


def _ocr_page_with_vlm(page: fitz.Page, page_number: int) -> str:
    """
    Renders a scanned or handwritten PDF page to JPEG and runs Gemini Vision OCR
    so college scanned notes and derivations are indexed instead of failing ingestion.
    """
    client = _get_gemini_client()
    if client is None:
        return ""

    try:
        pix = page.get_pixmap(dpi=OCR_RENDER_DPI, alpha=False)
        img = Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB")
        if max(img.size) > MAX_IMAGE_DIM:
            img.thumbnail((MAX_IMAGE_DIM, MAX_IMAGE_DIM), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        img.save(buf, format="JPEG", quality=85)
        jpeg_bytes = buf.getvalue()

        prompt_text = (
            f"Transcribe all readable text, headings, formulas (in LaTeX where helpful), "
            f"tables, and brief diagram labels from this scanned Page {page_number}. "
            "If the page is completely blank, reply with 'BLANK'."
        )
        resp = client.models.generate_content(
            model=settings.VISION_MODEL,
            contents=[
                types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
                prompt_text,
            ],
        )
        text = (resp.text or "").strip()
        if not text or text.upper().startswith("BLANK"):
            return ""
        return text
    except Exception as e:
        logger.warning("[Multimodal] OCR fallback failed on page %d: %s", page_number, e)
        return ""


def _clean_text(raw_text: str) -> str:
    cleaned = re.sub(r"[ \t]+", " ", raw_text or "")
    return re.sub(r"\n{3,}", "\n\n", cleaned).strip()


def extract_multimodal_pdf(pdf_path: str) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """
    End-to-end Multimodal PDF extraction using PyMuPDF (fitz), Pillow (PIL),
    Pandas, and a Vision-Language Model (VLM).

    Returns:
        (pages_for_chunking, stats_dict)
        where pages_for_chunking is a list of {"page_number": int, "text": str}
        combining extracted text, Pandas-formatted tables, and VLM image summaries.
    """
    path = Path(pdf_path)
    if not path.exists():
        raise FileNotFoundError(f"PDF file not found at: {pdf_path}")

    doc = fitz.open(str(path))
    total_pages = len(doc)
    fast_mode = total_pages > FAST_MODE_PAGE_THRESHOLD
    if fast_mode:
        logger.info(
            "[Multimodal] Fast-ingest mode enabled for large PDF (%d pages > %d); "
            "skipping upfront table/VLM scans (Stage 4 renders visuals on demand).",
            total_pages,
            FAST_MODE_PAGE_THRESHOLD,
        )

    records: list[dict[str, Any]] = []
    pending_images: list[tuple[int, str, bytes]] = []
    visual_image_pages: set[int] = set()
    ocr_pages_processed = 0
    seen_xrefs: set[int] = set()

    try:
        for page_idx, page in enumerate(doc):
            page_num = page_idx + 1

            if fast_mode and page_num % 50 == 0:
                print(f"[Multimodal] Extracting text: {page_num}/{total_pages} pages...")

            # 1. Extract plain text via PyMuPDF (very fast C++ engine)
            page_text = _clean_text(page.get_text("text"))
            if page_text:
                records.append({
                    "page_number": page_num,
                    "element_type": "text",
                    "content": page_text,
                    "char_count": len(page_text),
                })

            # 1b. OCR fallback for scanned / handwritten pages with sparse text
            if (
                len(page_text) < MIN_TEXT_CHARS_FOR_OCR
                and ocr_pages_processed < MAX_OCR_PAGES
            ):
                ocr_text = _ocr_page_with_vlm(page, page_num)
                if ocr_text:
                    ocr_pages_processed += 1
                    ocr_block = f"[OCR Page {page_num}]:\n{ocr_text}"
                    records.append({
                        "page_number": page_num,
                        "element_type": "ocr",
                        "content": ocr_block,
                        "char_count": len(ocr_block),
                    })

            # Fast path for large textbooks: only flag pages that contain images
            # so Stage 4 renders them on demand when the student asks visual Qs.
            if fast_mode:
                try:
                    if page.get_images(full=False):
                        visual_image_pages.add(page_num)
                except Exception:
                    pass
                continue

            # 2. Extract structured tables via PyMuPDF + Pandas (small/medium PDFs)
            try:
                tables = page.find_tables()
                for t_idx, table in enumerate(tables.tables):
                    df_table = table.to_pandas()
                    if not df_table.empty and df_table.shape[0] >= 1 and df_table.shape[1] >= 2:
                        df_table = df_table.fillna("").astype(str).map(
                            lambda v: re.sub(r"\s+", " ", v).strip()
                        )
                        table_md = df_table.to_markdown(index=False)
                        table_block = f"[Structured Table {t_idx + 1} on Page {page_num}]:\n{table_md}"
                        records.append({
                            "page_number": page_num,
                            "element_type": "table",
                            "content": table_block,
                            "char_count": len(table_block),
                        })
            except Exception as e:
                logger.debug("[Multimodal] Table extraction skipped on page %d: %s", page_num, e)

            # 3. Collect embedded images/charts for parallel VLM summarization
            if len(pending_images) < MAX_IMAGES_PER_PDF:
                for img_info in page.get_images(full=True):
                    if len(pending_images) >= MAX_IMAGES_PER_PDF:
                        break
                    xref = img_info[0]
                    if xref in seen_xrefs:
                        continue
                    seen_xrefs.add(xref)
                    visual_image_pages.add(page_num)

                    try:
                        base_img = doc.extract_image(xref)
                        raw_bytes = base_img.get("image")
                        if not raw_bytes:
                            continue

                        encoded = _resize_and_encode_image(raw_bytes)
                        if not encoded:
                            continue

                        b64_str, jpeg_bytes = encoded
                        pending_images.append((page_num, b64_str, jpeg_bytes))
                    except Exception as e:
                        logger.debug("[Multimodal] Image xref=%s skipped: %s", xref, e)
    finally:
        doc.close()

    # 3b. Run collected VLM image summaries in parallel (up to 4x faster)
    if pending_images:
        def _summarize_one(item: tuple[int, str, bytes]) -> tuple[int, str]:
            pno, b64_s, jpg_b = item
            return pno, summarize_image_with_vlm(b64_s, jpg_b, pno)

        with ThreadPoolExecutor(max_workers=VLM_MAX_WORKERS) as pool:
            for pno, summary in pool.map(_summarize_one, pending_images):
                if summary:
                    vis_block = f"[Visual / Chart Summary on Page {pno}]: {summary}"
                    records.append({
                        "page_number": pno,
                        "element_type": "image_summary",
                        "content": vis_block,
                        "char_count": len(vis_block),
                    })

    if not records:
        return [], {
            "pages": 0,
            "text_blocks": 0,
            "tables": 0,
            "images_summarized": 0,
            "ocr_pages": 0,
        }

    # Organize all extracted elements in a Pandas DataFrame
    df = pd.DataFrame(records)
    stats = {
        "pages": int(df["page_number"].nunique()),
        "text_blocks": int((df["element_type"] == "text").sum()),
        "tables": int((df["element_type"] == "table").sum()),
        "images_summarized": int((df["element_type"] == "image_summary").sum()),
        "ocr_pages": int((df["element_type"] == "ocr").sum()),
    }
    logger.info(
        "[Multimodal] Extracted DataFrame: %d rows | stats=%s",
        len(df), stats,
    )

    # Group back per page in document order with visual metadata flags (Stage 4 ready)
    pages_for_chunking: list[dict[str, Any]] = []
    for page_num, group in df.groupby("page_number", sort=True):
        combined_text = "\n\n".join(group["content"].tolist())
        element_types = set(group["element_type"].tolist())
        p_num = int(page_num)
        pages_for_chunking.append({
            "page_number": p_num,
            "text": combined_text,
            "has_images": ("image_summary" in element_types) or (p_num in visual_image_pages),
            "has_tables": "table" in element_types,
            "is_ocr": "ocr" in element_types,
        })

    return pages_for_chunking, stats

