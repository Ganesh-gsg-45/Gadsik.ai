import base64
import io
import logging
import re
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
    Uses a Vision-Language Model (VLM) to summarize charts, diagrams, and figures.
    Tries Groq VLM via LangChain first; falls back to Gemini 2.5 Flash Vision if
    the configured Groq model does not accept image_url inputs.
    """
    prompt_text = (
        f"This image was extracted from Page {page_number} of a PDF document. "
        "Describe what it shows in clear, factual detail. If it is a chart, graph, "
        "diagram, or table, extract key labels, trends, numbers, and relationships. "
        "If it is purely a decorative logo or blank graphic, reply with 'DECORATIVE'."
    )

    # 1. Try Groq via LangChain (Qwen / multimodal endpoint)
    if getattr(settings, "GROQ_API_KEY", None):
        try:
            vlm = ChatGroq(
                api_key=settings.GROQ_API_KEY,
                model="qwen/qwen3.8-27b",
                temperature=0.2,
                max_tokens=400,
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
            logger.debug("[Multimodal] Groq VLM unavailable (%s), using Gemini Vision.", e)

    # 2. Gemini 2.5 Flash Vision fallback
    if getattr(settings, "GEMINI_API_KEY", None):
        try:
            client = genai.Client(api_key=settings.GEMINI_API_KEY)
            resp = client.models.generate_content(
                model="gemini-2.5-flash",
                contents=[
                    types.Part.from_bytes(data=jpeg_bytes, mime_type="image/jpeg"),
                    prompt_text,
                ],
            )
            text = (resp.text or "").strip()
            if text and not text.upper().startswith("DECORATIVE"):
                return text
        except Exception as e:
            logger.warning("[Multimodal] Gemini Vision fallback failed on page %d: %s", page_number, e)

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
    records: list[dict[str, Any]] = []
    images_processed = 0
    seen_xrefs: set[int] = set()

    try:
        for page_idx, page in enumerate(doc):
            page_num = page_idx + 1

            # 1. Extract plain text via PyMuPDF
            page_text = _clean_text(page.get_text("text"))
            if page_text:
                records.append({
                    "page_number": page_num,
                    "element_type": "text",
                    "content": page_text,
                    "char_count": len(page_text),
                })

            # 2. Extract structured tables via PyMuPDF + Pandas
            try:
                tables = page.find_tables()
                for t_idx, table in enumerate(tables.tables):
                    df_table = table.to_pandas()
                    if not df_table.empty and df_table.shape[0] >= 1 and df_table.shape[1] >= 2:
                        # Clean newlines inside table cells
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

            # 3. Extract embedded images/charts via PyMuPDF + Pillow + VLM
            if images_processed < MAX_IMAGES_PER_PDF:
                for img_info in page.get_images(full=True):
                    if images_processed >= MAX_IMAGES_PER_PDF:
                        break
                    xref = img_info[0]
                    if xref in seen_xrefs:
                        continue
                    seen_xrefs.add(xref)

                    try:
                        base_img = doc.extract_image(xref)
                        raw_bytes = base_img.get("image")
                        if not raw_bytes:
                            continue

                        encoded = _resize_and_encode_image(raw_bytes)
                        if not encoded:
                            continue

                        b64_str, jpeg_bytes = encoded
                        summary = summarize_image_with_vlm(b64_str, jpeg_bytes, page_num)
                        images_processed += 1

                        if summary:
                            vis_block = f"[Visual / Chart Summary on Page {page_num}]: {summary}"
                            records.append({
                                "page_number": page_num,
                                "element_type": "image_summary",
                                "content": vis_block,
                                "char_count": len(vis_block),
                            })
                    except Exception as e:
                        logger.debug("[Multimodal] Image xref=%s skipped: %s", xref, e)
    finally:
        doc.close()

    if not records:
        return [], {"pages": 0, "text_blocks": 0, "tables": 0, "images_summarized": 0}

    # Organize all extracted elements in a Pandas DataFrame
    df = pd.DataFrame(records)
    stats = {
        "pages": int(df["page_number"].nunique()),
        "text_blocks": int((df["element_type"] == "text").sum()),
        "tables": int((df["element_type"] == "table").sum()),
        "images_summarized": int((df["element_type"] == "image_summary").sum()),
    }
    logger.info(
        "[Multimodal] Extracted DataFrame: %d rows | stats=%s",
        len(df), stats,
    )

    # Group back per page in document order for sentence-aware chunking
    pages_for_chunking: list[dict[str, Any]] = []
    for page_num, group in df.groupby("page_number", sort=True):
        combined_text = "\n\n".join(group["content"].tolist())
        pages_for_chunking.append({
            "page_number": int(page_num),
            "text": combined_text,
        })

    return pages_for_chunking, stats

