#!/usr/bin/env python3
"""
CORE Hybrid GRAG (LOCKED CORE SCHEMA ONLY) + PDF preprocessing + isolated RAG mode

DO NOT remove/modify existing GRAG logic:
- ingest: JSON -> Neo4j (Document/Page/Chunk + vector index)
- query: Neo4j hybrid retrieval -> Mistral answer with strict system prompt

ADD:
- preprocess: input_docs/ PDFs -> OCR+translate via qwen2.5vl:7b (Ollama) -> processed_json/ JSON pages
- isolated: isolated_docs/ PDFs -> OCR+translate -> chunk -> embed -> in-memory vector retrieval -> Mistral answer
"""

from __future__ import annotations

import argparse
import base64
import glob
import hashlib
import json
import os
import sys
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple
from datetime import datetime, timezone
# =========================
# EMBEDDED CONFIG (EDIT ME)
# =========================
CONFIG: Dict[str, Any] = {
    # ---- Neo4j ----
    "NEO4J_URI": "bolt://localhost:7687",
    "NEO4J_USER": "neo4j",
    "NEO4J_PASSWORD": "karthi123",  # <-- Neo4j credentials
    "NEO4J_DATABASE":"neo4j",     # e.g. "neo4j" or None

    # ---- Main GRAG ingestion ----
    # Required behavior: ingest uses JSON from processed_json/
    "JSON_DIR": "./processed_json",
    "JSON_GLOB": "*.json",

    # ---- Preprocess pipeline ----
    "INPUT_DOCS_DIR": "./input_docs",
    "PROCESSED_JSON_DIR": "./processed_json",
    "PDF_RENDER_DPI": 300,

    # ---- Isolated mode ----
    "ISOLATED_DOCS_DIR": "./isolated_docs",

    # ---- Chunking (LOCKED REQUIREMENTS) ----
    "CHUNK_MIN_TOKENS": 200,
    "CHUNK_MAX_TOKENS": 400,
    "CHUNK_OVERLAP_TOKENS": 50,  # must be 40–60

    # ---- Embeddings ----
    "EMBED_MODEL": "sentence-transformers/all-MiniLM-L6-v2",
    "EMBED_BATCH_SIZE": 32,

    # ---- Neo4j vector index ----
    "VECTOR_INDEX_NAME": "chunk_embedding_index",

    # ---- Retrieval ----
    "TOP_K": 6,
    "MIN_SCORE": 0.25,
    "MAX_CONTEXT_CHUNKS": 12,

    # ---- Ollama (LLMs) ----
    "OLLAMA_BASE_URL": "http://localhost:11434",
    "OLLAMA_VISION_MODEL": "qwen2.5vl:7b",
    "OLLAMA_ANSWER_MODEL": "mistral:latest",
    "OLLAMA_TIMEOUT_SEC": 300,

    # Vision model output sizing (IMPORTANT for long OCR/translation pages)
    "OLLAMA_TIMEOUT_SEC": 1800,      # 30 minutes per request for slow GPU
    "VISION_NUM_CTX": 8192,          # context for vision model
    "VISION_NUM_PREDICT": 16384,     # output budget for OCR+translation
    "VISION_MAX_RETRIES": 4,         # retry count


    # ---- LLM decoding (LOCKED REQUIREMENTS) ----
    "TEMPERATURE": 0.1,  # <= 0.1
    "TOP_P": 0.9,        # <= 0.9
    "SEED": 42,
    "LLM_N_CTX": 4096,
    "LLM_MAX_TOKENS": 512,

    "ISOLATED_MIN_SCORE": 0.10,          # lower than main, isolated-only
    "ISOLATED_FORCE_TOPK_IF_EMPTY": 3,   # if nothing above threshold, take top 3 anyway

}

# --- Hard anti-hallucination system instruction (MUST be exact) ---
LLM_SYSTEM_INSTRUCTION = (
    "You are a regulatory assistant.\n"
    "Answer ONLY using the provided context.\n"
    "If the answer is not explicitly present, say:\n"
    "'Answer not found in the document.'"
)


def _require(pkg: str, hint: str) -> None:
    print(f"Missing dependency: {pkg}\nInstall hint: {hint}", file=sys.stderr)


try:
    from neo4j import GraphDatabase
except Exception:
    _require("neo4j", "pip install neo4j")
    raise

try:
    import numpy as np
except Exception:
    _require("numpy", "pip install numpy")
    raise

try:
    from sentence_transformers import SentenceTransformer
except Exception:
    _require("sentence-transformers", "pip install sentence-transformers")
    raise

# PDF rendering (recommended: PyMuPDF)
try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None  # validated at runtime for preprocess/isolated


# -------------------------
# Stable IDs (deterministic)
# -------------------------
def stable_id(prefix: str, *parts: Any) -> str:
    h = hashlib.sha256()
    h.update(prefix.encode("utf-8"))
    for p in parts:
        h.update(b"\x1f")
        h.update(str(p).encode("utf-8"))
    return f"{prefix}_{h.hexdigest()[:24]}"

def preprocess_txts_to_json(input_dir: str, output_dir: str) -> None:
    """
    Converts each .txt in input_dir into ONE JSON file in output_dir
    with the required page-level schema (single page).

    For TXT files:
    - extracted_text: ORIGINAL text in source language (preserved exactly)
    - translated_text: English translation if not already English
    """
    if not os.path.isdir(input_dir):
        raise FileNotFoundError(f"Input folder does not exist: {input_dir}")
    os.makedirs(output_dir, exist_ok=True)

    txt_paths = sorted([
        os.path.join(input_dir, f)
        for f in os.listdir(input_dir)
        if f.lower().endswith(".txt") and os.path.isfile(os.path.join(input_dir, f))
    ])

    for txt_path in txt_paths:
        base = os.path.splitext(os.path.basename(txt_path))[0]
        out_path = os.path.join(output_dir, f"{base}.json")

        with open(txt_path, "r", encoding="utf-8", errors="strict") as f:
            original = f.read()

        # Check if text is already English (simple heuristic)
        # If text contains non-ASCII characters (e.g., Japanese, Chinese), translate it
        needs_translation = any(ord(ch) > 127 for ch in original[:1000])  # Check first 1000 chars

        if needs_translation:
            t0 = time.time()
            translated = ollama_translate_text(original, "English")
            elapsed = time.time() - t0
        else:
            # Already English, no translation needed
            translated = original
            elapsed = 0.0

        record = [{
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "document_name": base,
            "page_no": 1,
            "processing_time_sec": float(elapsed),
            "extracted_text": original,      # ORIGINAL language preserved
            "translated_text": translated,   # English translation
        }]

        with open(out_path, "w", encoding="utf-8") as w:
            json.dump(record, w, ensure_ascii=False, indent=2)

        print(f"[TXT] Processed {base}: {'translated' if needs_translation else 'already English'}")

def preprocess_docs_to_json(input_dir: str, output_dir: str, dpi: int = 300) -> None:
    """
    Wrapper: process BOTH PDFs and TXT files found in input_dir.
    Keeps existing PDF logic intact.
    """
    preprocess_pdfs_to_json(input_dir=input_dir, output_dir=output_dir, dpi=dpi)
    preprocess_txts_to_json(input_dir=input_dir, output_dir=output_dir)
# -------------------------
# Chunking (translated_text)
# -------------------------
@dataclass(frozen=True)
class ChunkSpan:
    text: str
    token_count: int
    overlap_tokens_with_prev: int
    start_char: int
    end_char: int


def _whitespace_tokens_with_spans(text: str) -> List[Tuple[int, int]]:
    spans: List[Tuple[int, int]] = []
    n = len(text)
    i = 0
    while i < n:
        while i < n and text[i].isspace():
            i += 1
        if i >= n:
            break
        j = i
        while j < n and not text[j].isspace():
            j += 1
        spans.append((i, j))
        i = j
    return spans


def chunk_translated_text(text: str, min_tokens: int, max_tokens: int, overlap_tokens: int) -> List[ChunkSpan]:
    """
    Chunk translated_text into 200–400 tokens with 40–60 overlap.
    Tokens are whitespace-delimited for translated_text. Offsets are exact char indices.
    """
    if not text or not text.strip():
        return []
    if not (200 <= min_tokens <= max_tokens <= 400):
        raise ValueError("Chunking bounds must satisfy 200 <= min_tokens <= max_tokens <= 400")
    if not (40 <= overlap_tokens <= 60):
        raise ValueError("Overlap must be 40–60 tokens")

    spans = _whitespace_tokens_with_spans(text)
    if not spans:
        return []

    windows: List[Dict[str, Any]] = []
    start_t = 0
    prev_start_t: Optional[int] = None

    while start_t < len(spans):
        end_t = min(start_t + max_tokens, len(spans))
        if end_t < len(spans) and (end_t - start_t) < min_tokens:
            end_t = min(start_t + min_tokens, len(spans))

        start_char = spans[start_t][0]
        end_char = spans[end_t - 1][1]
        overlap_with_prev = overlap_tokens if prev_start_t is not None else 0

        windows.append(
            {
                "start_t": start_t,
                "end_t": end_t,
                "span": ChunkSpan(
                    text=text[start_char:end_char],
                    token_count=end_t - start_t,
                    overlap_tokens_with_prev=overlap_with_prev,
                    start_char=start_char,
                    end_char=end_char,
                ),
            }
        )

        prev_start_t = start_t
        if end_t >= len(spans):
            break

        next_start = end_t - overlap_tokens
        if next_start <= start_t:
            next_start = end_t
        start_t = next_start

    # If page shorter than min_tokens, keep a single chunk
    if len(spans) < min_tokens:
        return [
            ChunkSpan(
                text=text[spans[0][0] : spans[-1][1]],
                token_count=len(spans),
                overlap_tokens_with_prev=0,
                start_char=spans[0][0],
                end_char=spans[-1][1],
            )
        ]

    # Ensure last chunk isn't tiny (shift start back if needed)
    last = windows[-1]
    if (last["end_t"] - last["start_t"]) < min_tokens:
        new_start = max(0, len(spans) - max_tokens)
        new_end = len(spans)
        windows[-1] = {
            "start_t": new_start,
            "end_t": new_end,
            "span": ChunkSpan(
                text=text[spans[new_start][0] : spans[new_end - 1][1]],
                token_count=new_end - new_start,
                overlap_tokens_with_prev=overlap_tokens if len(windows) > 1 else 0,
                start_char=spans[new_start][0],
                end_char=spans[new_end - 1][1],
            ),
        }

    return [w["span"] for w in windows]


# -------------------------
# Ollama HTTP helpers
# -------------------------
def _ollama_post_json(url: str, payload: Dict[str, Any], timeout_sec: int) -> Dict[str, Any]:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            body = resp.read().decode("utf-8")
            return json.loads(body)
    except urllib.error.HTTPError as e:
        msg = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Ollama HTTPError {e.code}: {msg}") from e
    except urllib.error.URLError as e:
        raise RuntimeError(
            f"Cannot reach Ollama at {url}. Is Ollama running?\n"
            f"Try: `ollama serve` (or ensure the service is running)."
        ) from e


def _extract_first_json_object(s: str) -> Optional[Dict[str, Any]]:
    if not s:
        return None

    s2 = s.strip()

    # Strip code fences if present
    if s2.startswith("```"):
        lines = s2.splitlines()
        if len(lines) >= 2:
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        s2 = "\n".join(lines).strip()

    # Try direct parse
    try:
        obj = json.loads(s2)
        return obj if isinstance(obj, dict) else None
    except Exception:
        pass

    # Brace matching
    start = s2.find("{")
    if start == -1:
        return None

    depth = 0
    for i in range(start, len(s2)):
        ch = s2[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                block = s2[start:i + 1]
                try:
                    obj = json.loads(block)
                    return obj if isinstance(obj, dict) else None
                except Exception:
                    return None
    return None




# -------------------------
# OCR + Translation via Qwen2.5-VL (Ollama)
# -------------------------
QWEN_OCR_TRANSLATE_PROMPT = (
    "You are an OCR and translation engine.\n"
    "\n"
    "TASK:\n"
    "1. Read the text from the image in its ORIGINAL LANGUAGE (Japanese, Chinese, Korean, etc.)\n"
    "2. Extract the text EXACTLY as it appears - DO NOT translate it in step 1\n"
    "3. After extraction, translate the extracted text to English\n"
    "\n"
    "CRITICAL RULES:\n"
    "- 'extracted_text': Must contain text in the SAME LANGUAGE as the image (e.g., if image is in Japanese, keep Japanese characters)\n"
    "- 'translated_text': Must contain the ENGLISH translation of the extracted text\n"
    "- Do NOT translate extracted_text - keep the original language!\n"
    "- Preserve line breaks, punctuation, and symbols in both fields\n"
    "- Do NOT add any text that is not visible in the image\n"
    "- Do NOT infer or guess missing words\n"
    "- If text is unreadable, leave it blank\n"
    "\n"
    "OUTPUT FORMAT (STRICT JSON ONLY):\n"
    "{\"extracted_text\": \"<original language text here>\", \"translated_text\": \"<English translation here>\"}\n"
    "\n"
    "EXAMPLE:\n"
    "If image shows: 「こんにちは世界」\n"
    "Correct output: {\"extracted_text\": \"こんにちは世界\", \"translated_text\": \"Hello World\"}\n"
    "WRONG output: {\"extracted_text\": \"Hello World\", \"translated_text\": \"Hello World\"}\n"
)


def qwen_ocr_translate_page_image(png_bytes: bytes) -> Tuple[str, str]:
    """
    OCR + translate in ONE prompt (per call). Retries by increasing output budget
    if the model returns incomplete JSON or misses required keys.
    """
    base = str(CONFIG["OLLAMA_BASE_URL"]).rstrip("/")
    timeout = int(CONFIG["OLLAMA_TIMEOUT_SEC"])
    model = str(CONFIG["OLLAMA_VISION_MODEL"])

    img_b64 = base64.b64encode(png_bytes).decode("utf-8")

    num_ctx = int(CONFIG.get("VISION_NUM_CTX", CONFIG["LLM_N_CTX"]))
    base_num_predict = int(CONFIG.get("VISION_NUM_PREDICT", 16384))
    max_retries = int(CONFIG.get("VISION_MAX_RETRIES", 4))

    gen_url = f"{base}/api/generate"
    chat_url = f"{base}/api/chat"

    def call_generate(num_predict: int, extra_strict: bool) -> str:
        sys_prompt = QWEN_OCR_TRANSLATE_PROMPT
        if extra_strict:
            sys_prompt += (
                "\nIMPORTANT:\n"
                "- Output MUST be valid JSON ONLY.\n"
                "- Include BOTH keys exactly: extracted_text and translated_text.\n"
                "- Do NOT add any other keys.\n"
                "- Do NOT add any surrounding text.\n"
            )

        payload = {
            "model": model,
            "prompt": sys_prompt,
            "images": [img_b64],
            "stream": False,
            "format": "json",
            "options": {
                "temperature": 0.0,
                "top_p": 0.9,
                "seed": int(CONFIG["SEED"]),
                "num_ctx": num_ctx,
                "num_predict": num_predict,
            },
        }
        resp = _ollama_post_json(gen_url, payload, timeout_sec=timeout)
        return str(resp.get("response", "") or "")

    def call_chat(num_predict: int, extra_strict: bool) -> str:
        sys_prompt = QWEN_OCR_TRANSLATE_PROMPT
        if extra_strict:
            sys_prompt += (
                "\nIMPORTANT:\n"
                "- Output MUST be valid JSON ONLY.\n"
                "- Include BOTH keys exactly: extracted_text and translated_text.\n"
                "- Do NOT add any other keys.\n"
                "- Do NOT add any surrounding text.\n"
            )

        payload = {
            "model": model,
            "stream": False,
            "format": "json",
            "messages": [
                {"role": "system", "content": sys_prompt},
                {"role": "user", "content": "Return ONLY the JSON object.", "images": [img_b64]},
            ],
            "options": {
                "temperature": 0.0,
                "top_p": 0.9,
                "seed": int(CONFIG["SEED"]),
                "num_ctx": num_ctx,
                "num_predict": num_predict,
            },
        }
        resp = _ollama_post_json(chat_url, payload, timeout_sec=timeout)
        if isinstance(resp, dict) and "message" in resp and isinstance(resp["message"], dict):
            return str(resp["message"].get("content", "") or "")
        return ""

    last_content = ""

    # Retry plan: increase output budget aggressively
    # (keeps ONE prompt per call; just requests more output tokens)
    for attempt in range(max_retries):
        num_predict = base_num_predict * (2 ** attempt)
        extra_strict = (attempt > 0)

        # Prefer generate; fallback to chat if needed
        try:
            last_content = call_generate(num_predict=num_predict, extra_strict=extra_strict)
        except Exception:
            last_content = call_chat(num_predict=num_predict, extra_strict=extra_strict)

        obj: Optional[Dict[str, Any]] = None
        try:
            parsed = json.loads(last_content)
            obj = parsed if isinstance(parsed, dict) else None
        except Exception:
            obj = _extract_first_json_object(last_content)

        if obj and "extracted_text" in obj and "translated_text" in obj:
            extracted = str(obj.get("extracted_text") or "")
            translated = str(obj.get("translated_text") or "")
            return extracted, translated

    # Hard fail with a readable debug snippet
    snippet = (last_content or "").replace("\n", "\\n").replace("\r", "\\r")[:1200]
    raise RuntimeError(
        "Qwen2.5-VL did not return the required strict JSON with keys "
        "`extracted_text` and `translated_text`.\n"
        f"Model output snippet: {snippet}"
    )



# -------------------------
# PDF -> page images (PNG bytes)
# -------------------------
def render_pdf_to_png_pages(pdf_path: str, dpi: int) -> List[bytes]:
    if fitz is None:
        raise RuntimeError("PyMuPDF is required for PDF rendering. Install: pip install pymupdf")

    doc = fitz.open(pdf_path)
    png_pages: List[bytes] = []
    try:
        zoom = float(dpi) / 72.0
        mat = fitz.Matrix(zoom, zoom)
        for i in range(doc.page_count):
            page = doc.load_page(i)
            pix = page.get_pixmap(matrix=mat, alpha=False)
            png_pages.append(pix.tobytes("png"))
    finally:
        doc.close()
    return png_pages


def iso_utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


# =========================
# Neo4j access layer (CORE)
# =========================
class Neo4jCore:
    def __init__(self, uri: str, user: str, password: str, database: Optional[str] = None):
        self.driver = GraphDatabase.driver(uri, auth=(user, password))
        self.database = database

    def close(self) -> None:
        self.driver.close()

    def _session(self):
        return self.driver.session(database=self.database) if self.database else self.driver.session()

    def ensure_schema(self) -> None:
        cyphers = [
            "CREATE CONSTRAINT document_id_unique IF NOT EXISTS FOR (d:Document) REQUIRE d.document_id IS UNIQUE",
            "CREATE CONSTRAINT page_id_unique IF NOT EXISTS FOR (p:Page) REQUIRE p.page_id IS UNIQUE",
            "CREATE CONSTRAINT chunk_id_unique IF NOT EXISTS FOR (c:Chunk) REQUIRE c.chunk_id IS UNIQUE",
            "CREATE INDEX page_doc_page_no IF NOT EXISTS FOR (p:Page) ON (p.document_name, p.page_no)",
            "CREATE INDEX chunk_doc_page_idx IF NOT EXISTS FOR (c:Chunk) ON (c.document_name, c.page_no, c.chunk_index)",
        ]
        with self._session() as s:
            for q in cyphers:
                s.run(q)

    def ensure_vector_index(self, index_name: str, dimensions: int) -> None:
        with self._session() as s:
            existing = s.run(
                "SHOW INDEXES YIELD name, type WHERE name = $n RETURN name, type",
                n=index_name,
            ).data()
            if existing:
                return
            s.run(
                f"""
                CREATE VECTOR INDEX {index_name}
                FOR (c:Chunk) ON (c.embedding)
                OPTIONS {{
                  indexConfig: {{
                    `vector.dimensions`: $dims,
                    `vector.similarity_function`: 'cosine'
                  }}
                }}
                """,
                dims=dimensions,
            )

    def upsert_document(self, document_id: str, document_name: str, source_type: str, chunking_policy: str) -> None:
        with self._session() as s:
            s.run(
                """
                MERGE (d:Document {document_id: $document_id})
                SET d.document_name = $document_name,
                    d.source_type = $source_type,
                    d.chunking_policy = $chunking_policy
                """,
                document_id=document_id,
                document_name=document_name,
                source_type=source_type,
                chunking_policy=chunking_policy,
            )

    def upsert_pages_and_link(self, document_id: str, pages: List[Dict[str, Any]]) -> None:
        with self._session() as s:
            s.run(
                """
                UNWIND $pages AS p
                MERGE (pg:Page {page_id: p.page_id})
                SET pg.document_name = p.document_name,
                    pg.page_no = p.page_no,
                    pg.timestamp = p.timestamp,
                    pg.processing_time_sec = p.processing_time_sec,
                    pg.translated_text = p.translated_text,
                    pg.extracted_text = p.extracted_text
                WITH pg
                MATCH (d:Document {document_id: $document_id})
                MERGE (d)-[:HAS_PAGE]->(pg)
                """,
                pages=pages,
                document_id=document_id,
            )

            s.run(
                """
                MATCH (d:Document {document_id: $document_id})-[:HAS_PAGE]->(p:Page)
                OPTIONAL MATCH (p)-[r:NEXT_PAGE]->()
                DELETE r
                """,
                document_id=document_id,
            )
            s.run(
                """
                MATCH (d:Document {document_id: $document_id})-[:HAS_PAGE]->(p:Page)
                WITH p ORDER BY p.page_no
                WITH collect(p) AS pages
                UNWIND range(0, size(pages)-2) AS i
                WITH pages[i] AS p1, pages[i+1] AS p2
                MERGE (p1)-[:NEXT_PAGE]->(p2)
                """,
                document_id=document_id,
            )

    def upsert_chunks_for_page(self, page_id: str, chunks: List[Dict[str, Any]]) -> None:
        with self._session() as s:
            s.run(
                """
                UNWIND $chunks AS c
                MERGE (ck:Chunk {chunk_id: c.chunk_id})
                SET ck.document_name = c.document_name,
                    ck.page_no = c.page_no,
                    ck.chunk_index = c.chunk_index,
                    ck.translated_text = c.translated_text,
                    ck.token_count = c.token_count,
                    ck.overlap_tokens_with_prev = c.overlap_tokens_with_prev,
                    ck.start_char_in_page_translated = c.start_char_in_page_translated,
                    ck.end_char_in_page_translated = c.end_char_in_page_translated,
                    ck.embedding = c.embedding
                WITH ck
                MATCH (p:Page {page_id: $page_id})
                MERGE (p)-[:HAS_CHUNK]->(ck)
                """,
                chunks=chunks,
                page_id=page_id,
            )

            s.run(
                """
                MATCH (p:Page {page_id: $page_id})-[:HAS_CHUNK]->(c:Chunk)
                OPTIONAL MATCH (c)-[r:NEXT_CHUNK]->()
                DELETE r
                """,
                page_id=page_id,
            )
            s.run(
                """
                MATCH (p:Page {page_id: $page_id})-[:HAS_CHUNK]->(c:Chunk)
                WITH c ORDER BY c.chunk_index
                WITH collect(c) AS chunks
                UNWIND range(0, size(chunks)-2) AS i
                WITH chunks[i] AS c1, chunks[i+1] AS c2
                MERGE (c1)-[:NEXT_CHUNK]->(c2)
                """,
                page_id=page_id,
            )

    def vector_search_chunks(self, index_name: str, query_embedding: List[float], top_k: int):
        with self._session() as s:
            res = s.run(
                """
                CALL db.index.vector.queryNodes($index_name, $top_k, $embedding)
                YIELD node, score
                RETURN node, score
                ORDER BY score DESC
                """,
                index_name=index_name,
                top_k=top_k,
                embedding=query_embedding,
            ).data()
        return [(dict(r["node"]), float(r["score"])) for r in res]

    def expand_context_core(self, seed_chunk_ids: List[str]) -> List[Dict[str, Any]]:
        if not seed_chunk_ids:
            return []
        with self._session() as s:
            row = s.run(
                """
                MATCH (seed:Chunk)
                WHERE seed.chunk_id IN $seed_ids

                MATCH (p:Page {document_name: seed.document_name, page_no: seed.page_no})-[:HAS_CHUNK]->(pc:Chunk)
                OPTIONAL MATCH (seed)<-[:NEXT_CHUNK]-(prev:Chunk)
                OPTIONAL MATCH (seed)-[:NEXT_CHUNK]->(nxt:Chunk)

                RETURN
                  collect(DISTINCT seed) AS seeds,
                  collect(DISTINCT pc) AS page_chunks,
                  collect(DISTINCT prev) AS prevs,
                  collect(DISTINCT nxt) AS nexts
                """,
                seed_ids=seed_chunk_ids,
            ).single()

        out: List[Dict[str, Any]] = []
        for k in ("seeds", "page_chunks", "prevs", "nexts"):
            for n in row[k]:
                if n is not None:
                    out.append(dict(n))
        return out


# -------------------------
# Embedding
# -------------------------
class Embedder:
    def __init__(self, model_name_or_path: str):
        self.model = SentenceTransformer(model_name_or_path)
        probe = self.model.encode(["dim_probe"], normalize_embeddings=True)
        self.dim = int(np.asarray(probe).shape[-1])

    def encode(self, texts: List[str]) -> List[List[float]]:
        arr = self.model.encode(
            texts,
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False,
        )
        arr = np.asarray(arr, dtype=np.float32)
        return [v.tolist() for v in arr]


# -------------------------
# Mistral answering via Ollama
# -------------------------
class OllamaAnswerLLM:
    """
    Answering model (Mistral) via Ollama /api/generate.
    Uses the EXACT system instruction and deterministic decoding.
    """

    def generate(self, context: str, question: str) -> str:
        base = str(CONFIG["OLLAMA_BASE_URL"]).rstrip("/")
        url = f"{base}/api/generate"
        timeout = int(CONFIG["OLLAMA_TIMEOUT_SEC"])
        model = str(CONFIG["OLLAMA_ANSWER_MODEL"])

        temperature = float(CONFIG["TEMPERATURE"])
        top_p = float(CONFIG["TOP_P"])
        if temperature > 0.1 or top_p > 0.9:
            raise ValueError("Deterministic decoding violated: require temperature<=0.1 and top_p<=0.9")

        prompt = f"Context:\n{context}\n\nQuestion:\n{question}"

        payload = {
            "model": model,
            "prompt": prompt,
            "system": LLM_SYSTEM_INSTRUCTION,  # MUST be exact
            "stream": False,
            "options": {
                "temperature": temperature,
                "top_p": top_p,
                "seed": int(CONFIG["SEED"]),
                "num_ctx": int(CONFIG["LLM_N_CTX"]),
                "num_predict": int(CONFIG["LLM_MAX_TOKENS"]),
            },
        }

        resp = _ollama_post_json(url, payload, timeout_sec=timeout)
        text = str(resp.get("response", "") or "").strip()
        return text


# -------------------------
# Main GRAG ingestion (UNCHANGED LOGIC; directory default set to processed_json/)
# -------------------------
def load_pages_from_json(path: str) -> List[Dict[str, Any]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f)
    if not isinstance(data, list):
        raise ValueError(f"JSON must be a list of page objects: {path}")
    return data


def ingest_json_files(neo: Neo4jCore, embedder: Embedder, json_paths: List[str]) -> None:
    print(f"[INGEST] Ensuring Neo4j schema...")
    neo.ensure_schema()
    print(f"[INGEST] Ensuring vector index: {CONFIG['VECTOR_INDEX_NAME']} (dim={embedder.dim})")
    neo.ensure_vector_index(CONFIG["VECTOR_INDEX_NAME"], embedder.dim)

    chunking_policy = "200-400 tokens; 40-60 overlap (translated_text authoritative)"

    for jp in json_paths:
        print(f"[INGEST] Processing: {os.path.basename(jp)}")
        pages_raw = load_pages_from_json(jp)
        if not pages_raw:
            print(f"[INGEST] ⚠️  Empty JSON: {jp}")
            continue

        doc_name = pages_raw[0].get("document_name")
        if not doc_name:
            raise ValueError(f"Missing document_name in first page object: {jp}")

        for obj in pages_raw:
            if obj.get("document_name") != doc_name:
                raise ValueError(f"Inconsistent document_name within {jp}")

        print(f"[INGEST]   Document: {doc_name}, Pages: {len(pages_raw)}")

        document_id = stable_id("doc", doc_name)
        print(f"[INGEST]   Creating document node...")
        neo.upsert_document(
            document_id=document_id,
            document_name=doc_name,
            source_type="json_pages",
            chunking_policy=chunking_policy,
        )

        pages_sorted = sorted(pages_raw, key=lambda x: int(x.get("page_no", 0)))
        page_nodes: List[Dict[str, Any]] = []
        for p in pages_sorted:
            page_no = int(p["page_no"])
            page_id = stable_id("page", doc_name, page_no)
            page_nodes.append(
                {
                    "page_id": page_id,
                    "document_name": doc_name,
                    "page_no": page_no,
                    "timestamp": p.get("timestamp"),
                    "processing_time_sec": p.get("processing_time_sec"),
                    "translated_text": p.get("translated_text", "") or "",
                    "extracted_text": p.get("extracted_text", "") or "",
                }
            )

        print(f"[INGEST]   Creating page nodes and relationships...")
        neo.upsert_pages_and_link(document_id, page_nodes)

        total_chunks = 0
        for page in page_nodes:
            translated_text = page["translated_text"]
            if not translated_text.strip():
                print(f"[INGEST]   Page {page['page_no']}: Empty, skipping")
                continue

            print(f"[INGEST]   Page {page['page_no']}: Chunking text ({len(translated_text)} chars)...")
            spans = chunk_translated_text(
                translated_text,
                min_tokens=int(CONFIG["CHUNK_MIN_TOKENS"]),
                max_tokens=int(CONFIG["CHUNK_MAX_TOKENS"]),
                overlap_tokens=int(CONFIG["CHUNK_OVERLAP_TOKENS"]),
            )
            if not spans:
                print(f"[INGEST]   Page {page['page_no']}: No chunks created")
                continue

            print(f"[INGEST]   Page {page['page_no']}: Created {len(spans)} chunks, embedding...")
            texts = [s.text for s in spans]  # embeddings ONLY from translated_text
            embeddings: List[List[float]] = []
            bs = int(CONFIG["EMBED_BATCH_SIZE"])
            for i in range(0, len(texts), bs):
                embeddings.extend(embedder.encode(texts[i : i + bs]))

            chunk_nodes: List[Dict[str, Any]] = []
            for idx, (span, emb) in enumerate(zip(spans, embeddings)):
                chunk_id = stable_id("chunk", page["document_name"], int(page["page_no"]), idx)
                chunk_nodes.append(
                    {
                        "chunk_id": chunk_id,
                        "document_name": page["document_name"],
                        "page_no": int(page["page_no"]),
                        "chunk_index": idx,
                        "translated_text": span.text,
                        "token_count": int(span.token_count),
                        "overlap_tokens_with_prev": int(span.overlap_tokens_with_prev),
                        "start_char_in_page_translated": int(span.start_char),
                        "end_char_in_page_translated": int(span.end_char),
                        "embedding": emb,
                    }
                )

            print(f"[INGEST]   Page {page['page_no']}: Saving {len(chunk_nodes)} chunks to Neo4j...")
            neo.upsert_chunks_for_page(page["page_id"], chunk_nodes)
            total_chunks += len(chunk_nodes)

        print(f"[INGEST] ✅ {doc_name}: {len(pages_raw)} pages, {total_chunks} chunks ingested")


# -------------------------
# Main GRAG retrieval (UNCHANGED LOGIC)
# -------------------------
@dataclass
class RetrievedChunk:
    chunk_id: str
    document_name: str
    page_no: int
    chunk_index: int
    translated_text: str
    score: float


def hybrid_retrieve(neo: Neo4jCore, embedder: Embedder, query: str) -> List[RetrievedChunk]:
    q_emb = embedder.encode([query])[0]
    hits = neo.vector_search_chunks(CONFIG["VECTOR_INDEX_NAME"], q_emb, int(CONFIG["TOP_K"]))
    hits = [(c, s) for (c, s) in hits if s >= float(CONFIG["MIN_SCORE"])]
    if not hits:
        return []

    seed_ids = [c["chunk_id"] for (c, _) in hits]
    expanded = neo.expand_context_core(seed_ids)

    seed_score = {c["chunk_id"]: float(s) for (c, s) in hits}
    seed_pages: Dict[Tuple[str, int], float] = {}
    for c, s in hits:
        key = (str(c["document_name"]), int(c["page_no"]))
        seed_pages[key] = max(seed_pages.get(key, 0.0), float(s))

    best_score: Dict[str, float] = {}
    for c in expanded:
        cid = c.get("chunk_id")
        if not cid:
            continue
        doc = str(c.get("document_name"))
        pno = int(c.get("page_no"))
        score = seed_score[cid] if cid in seed_score else 0.60 * seed_pages.get((doc, pno), 0.0)
        best_score[cid] = max(best_score.get(cid, 0.0), float(score))

    retrieved: Dict[str, RetrievedChunk] = {}
    for c in expanded:
        cid = c.get("chunk_id")
        if not cid or cid not in best_score:
            continue
        rc = RetrievedChunk(
            chunk_id=str(cid),
            document_name=str(c.get("document_name")),
            page_no=int(c.get("page_no")),
            chunk_index=int(c.get("chunk_index")),
            translated_text=str(c.get("translated_text") or ""),
            score=float(best_score[cid]),
        )
        if cid not in retrieved or rc.score > retrieved[cid].score:
            retrieved[cid] = rc

    out = list(retrieved.values())
    out.sort(key=lambda x: x.score, reverse=True)
    out = out[: int(CONFIG["MAX_CONTEXT_CHUNKS"])]
    out.sort(key=lambda x: (x.document_name, x.page_no, x.chunk_index))
    return out


def format_context(chunks: List[RetrievedChunk]) -> str:
    parts: List[str] = []
    for c in chunks:
        header = f"[{c.document_name} | page {c.page_no} | chunk {c.chunk_index}]"
        parts.append(f"{header}\n{c.translated_text}".strip())
    return "\n\n".join(parts).strip()


# =========================
# PART 1 — PDF → JSON PREPROCESSING PIPELINE
# =========================
def verify_folder_exists(path: str) -> None:
    if not os.path.isdir(path):
        raise FileNotFoundError(f"Required folder not found: {path}")


def ensure_folder(path: str) -> None:
    os.makedirs(path, exist_ok=True)


def preprocess_pdfs_to_json(input_dir: str, output_dir: str, dpi: int) -> None:
    print(f"[PDF] Starting PDF preprocessing from: {input_dir}")
    verify_folder_exists(input_dir)
    ensure_folder(output_dir)

    pdf_paths = sorted(glob.glob(os.path.join(input_dir, "*.pdf")))
    if not pdf_paths:
        print(f"[PDF] ⚠️  No PDF files found in: {input_dir}")
        return

    print(f"[PDF] Found {len(pdf_paths)} PDF file(s) to process")

    for pdf_path in pdf_paths:
        base = os.path.basename(pdf_path)
        doc_name = os.path.splitext(base)[0]

        print(f"[PDF] Processing: {doc_name}")
        print(f"[PDF]   Rendering pages at {dpi} DPI...")
        png_pages = render_pdf_to_png_pages(pdf_path, dpi=dpi)
        print(f"[PDF]   Rendered {len(png_pages)} page(s)")

        out_rows: List[Dict[str, Any]] = []
        for i, png in enumerate(png_pages):
            page_no = i + 1
            print(f"[PDF]   Page {page_no}/{len(png_pages)}: Starting OCR + Translation...")
            t0 = time.perf_counter()
            extracted, translated = qwen_ocr_translate_page_image(png)
            t1 = time.perf_counter()

            print(f"[PDF]   Page {page_no}/{len(png_pages)}: ✅ Done in {t1 - t0:.2f}s")
            print(f"[PDF]     Extracted language: {'English' if all(ord(c) < 128 for c in extracted[:100]) else 'Non-English (Japanese/Chinese/etc.)'}")
            print(f"[PDF]     Extracted chars: {len(extracted)}, Translated chars: {len(translated)}")

            out_rows.append(
                {
                    "timestamp": iso_utc_now(),
                    "document_name": doc_name,
                    "page_no": int(page_no),
                    "processing_time_sec": float(t1 - t0),
                    "extracted_text": extracted,
                    "translated_text": translated,
                }
            )

        out_path = os.path.join(output_dir, f"{doc_name}.json")
        with open(out_path, "w", encoding="utf-8") as f:
            json.dump(out_rows, f, ensure_ascii=False, indent=2)
        print(f"[PDF] ✅ Saved: {out_path}")
        print(f"[PDF] {'='*50}")


# =========================
# PART 3 — ISOLATED RAG MODE (NO Neo4j)
# =========================
@dataclass(frozen=True)
class IsoChunk:
    document_name: str
    page_no: int
    chunk_index: int
    translated_text: str
    embedding: np.ndarray  # normalized float32
    score: float = 0.0


def isolated_build_chunks_from_pdfs(pdf_dir: str, dpi: int, embedder: Embedder) -> List[IsoChunk]:
    verify_folder_exists(pdf_dir)
    pdf_paths = sorted(glob.glob(os.path.join(pdf_dir, "*.pdf")))
    if not pdf_paths:
        return []

    all_chunks: List[Tuple[str, int, int, str]] = []  # (doc, page_no, chunk_index, text)

    for pdf_path in pdf_paths:
        doc_name = os.path.splitext(os.path.basename(pdf_path))[0]
        png_pages = render_pdf_to_png_pages(pdf_path, dpi=dpi)

        for i, png in enumerate(png_pages):
            page_no = i + 1
            # OCR + translate (same Qwen logic)
            extracted, translated = qwen_ocr_translate_page_image(png)
            # extracted is intentionally unused here except produced by the same pipeline
            _ = extracted

            spans = chunk_translated_text(
                translated,
                min_tokens=int(CONFIG["CHUNK_MIN_TOKENS"]),
                max_tokens=int(CONFIG["CHUNK_MAX_TOKENS"]),
                overlap_tokens=int(CONFIG["CHUNK_OVERLAP_TOKENS"]),
            )
            for idx, span in enumerate(spans):
                all_chunks.append((doc_name, int(page_no), int(idx), span.text))

    if not all_chunks:
        return []

    # Embed all chunk texts (translated_text only)
    texts = [t[3] for t in all_chunks]
    embs: List[List[float]] = []
    bs = int(CONFIG["EMBED_BATCH_SIZE"])
    for i in range(0, len(texts), bs):
        embs.extend(embedder.encode(texts[i : i + bs]))

    out: List[IsoChunk] = []
    for (doc, pno, cidx, txt), emb in zip(all_chunks, embs):
        out.append(
            IsoChunk(
                document_name=doc,
                page_no=pno,
                chunk_index=cidx,
                translated_text=txt,
                embedding=np.asarray(emb, dtype=np.float32),  # already normalized
            )
        )
    return out

def isolated_build_chunks_from_docs(doc_dir: str, dpi: int, embedder) -> list:
    """
    Builds isolated chunks from BOTH PDFs and TXT files in doc_dir.
    PDF path uses existing OCR+translate logic.
    TXT path uses direct translate to English.
    """
    chunks = []

    # PDFs (existing behavior)
    chunks.extend(isolated_build_chunks_from_pdfs(pdf_dir=doc_dir, dpi=dpi, embedder=embedder))

    # TXT
    txt_paths = sorted(glob.glob(os.path.join(doc_dir, "*.txt")))
    for txt_path in txt_paths:
        base = os.path.splitext(os.path.basename(txt_path))[0]
        with open(txt_path, "r", encoding="utf-8", errors="strict") as f:
            original = f.read()
        translated = original

        # Reuse your existing chunking+embedding logic used elsewhere.
        # If you already have a function that chunks page text, call it here.
        # Example: page_no=1 and document_name=base
        page_chunks = chunk_text_with_overlap(
            translated_text=translated,
            document_name=base,
            page_no=1,
        )
        # Embed + add to list
        for ch in page_chunks:
            ch.embedding = embedder.embed(ch.translated_text)
            chunks.append(ch)

    return chunks

def isolated_vector_retrieve(chunks: List[IsoChunk], embedder: Embedder, question: str) -> List[IsoChunk]:
    if not chunks:
        return []

    q = np.asarray(embedder.encode([question])[0], dtype=np.float32)
    scores = np.array([float(np.dot(c.embedding, q)) for c in chunks], dtype=np.float32)

    top_k = int(CONFIG["TOP_K"])
    max_ctx = int(CONFIG["MAX_CONTEXT_CHUNKS"])

    min_score = float(CONFIG.get("ISOLATED_MIN_SCORE", CONFIG["MIN_SCORE"]))
    force_topk = int(CONFIG.get("ISOLATED_FORCE_TOPK_IF_EMPTY", 0))

    idxs = scores.argsort()[::-1]

    # primary: thresholded seeds
    seeds: List[IsoChunk] = []
    for ix in idxs[:top_k]:
        if float(scores[ix]) >= min_score:
            c = chunks[int(ix)]
            seeds.append(
                IsoChunk(
                    document_name=c.document_name,
                    page_no=c.page_no,
                    chunk_index=c.chunk_index,
                    translated_text=c.translated_text,
                    embedding=c.embedding,
                    score=float(scores[ix]),
                )
            )

    # fallback: if nothing passes threshold but docs exist, take top-N anyway (isolated only)
    if not seeds and force_topk > 0:
        for ix in idxs[:force_topk]:
            c = chunks[int(ix)]
            seeds.append(
                IsoChunk(
                    document_name=c.document_name,
                    page_no=c.page_no,
                    chunk_index=c.chunk_index,
                    translated_text=c.translated_text,
                    embedding=c.embedding,
                    score=float(scores[ix]),
                )
            )

    if not seeds:
        return []

    # ... keep your existing in-memory same-page/adjacent expansion and ranking ...


    # Optional local context expansion without Neo4j:
    # include same-page chunks + adjacent chunk indices, purely in-memory.
    seed_pages = {(s.document_name, s.page_no) for s in seeds}
    seed_keys = {(s.document_name, s.page_no, s.chunk_index) for s in seeds}

    expanded: Dict[Tuple[str, int, int], IsoChunk] = {}
    for s in seeds:
        expanded[(s.document_name, s.page_no, s.chunk_index)] = s

    for c in chunks:
        key_page = (c.document_name, c.page_no)
        key = (c.document_name, c.page_no, c.chunk_index)
        if key_page in seed_pages:
            # same page (assign conservative derived score)
            if key not in expanded:
                expanded[key] = IsoChunk(
                    document_name=c.document_name,
                    page_no=c.page_no,
                    chunk_index=c.chunk_index,
                    translated_text=c.translated_text,
                    embedding=c.embedding,
                    score=0.60 * max(s.score for s in seeds if (s.document_name, s.page_no) == key_page),
                )

        # adjacent indices to any seed (prev/next)
        if (c.document_name, c.page_no, c.chunk_index + 1) in seed_keys or (c.document_name, c.page_no, c.chunk_index - 1) in seed_keys:
            if key not in expanded:
                expanded[key] = IsoChunk(
                    document_name=c.document_name,
                    page_no=c.page_no,
                    chunk_index=c.chunk_index,
                    translated_text=c.translated_text,
                    embedding=c.embedding,
                    score=0.80 * max(s.score for s in seeds if (s.document_name, s.page_no) == key_page),
                )

    # rank/dedup, keep max_ctx, then order for readability
    items = list(expanded.values())
    items.sort(key=lambda x: x.score, reverse=True)
    items = items[:max_ctx]
    items.sort(key=lambda x: (x.document_name, x.page_no, x.chunk_index))
    return items


def format_isolated_context(chunks: List[IsoChunk]) -> str:
    parts: List[str] = []
    for c in chunks:
        header = f"[{c.document_name} | page {c.page_no} | chunk {c.chunk_index}]"
        parts.append(f"{header}\n{c.translated_text}".strip())
    return "\n\n".join(parts).strip()

# =========================
# Language utilities (BACKEND)
# =========================

def detect_japanese(text: str) -> bool:
    """
    Heuristic: Japanese if contains Hiragana/Katakana/CJK.
    """
    if not text:
        return False
    for ch in text:
        o = ord(ch)
        if (0x3040 <= o <= 0x309F) or (0x30A0 <= o <= 0x30FF) or (0x4E00 <= o <= 0x9FFF) or (0x3400 <= o <= 0x4DBF):
            return True
    return False


TRANSLATE_SYSTEM_PROMPT = (
    "You are a translation engine.\n"
    "Translate the user's text accurately.\n"
    "Do NOT summarize.\n"
    "Do NOT add explanations.\n"
    "Output ONLY the translated text."
)


def ollama_translate_text(text: str, target_language: str) -> str:
    """
    Deterministic translation using Ollama text model (CONFIG['OLLAMA_ANSWER_MODEL']).
    Output is ONLY translated text.
    """
    text = (text or "").strip()
    if not text:
        return ""

    base = str(CONFIG["OLLAMA_BASE_URL"]).rstrip("/")
    url = f"{base}/api/generate"
    timeout = int(CONFIG.get("OLLAMA_TIMEOUT_SEC", 300))
    model = str(CONFIG["OLLAMA_ANSWER_MODEL"])

    prompt = f"Translate to {target_language}:\n\n{text}"

    payload = {
        "model": model,
        "prompt": prompt,
        "system": TRANSLATE_SYSTEM_PROMPT,
        "stream": False,
        "options": {
            "temperature": 0.0,
            "top_p": 0.9,
            "seed": int(CONFIG.get("SEED", 42)),
            "num_ctx": int(CONFIG.get("LLM_N_CTX", 4096)),
            "num_predict": int(CONFIG.get("LLM_MAX_TOKENS", 512)),
        },
    }

    resp = _ollama_post_json(url, payload, timeout_sec=timeout)
    return str(resp.get("response", "") or "").strip()


def prepare_bilingual_query(user_query: str) -> Dict[str, str]:
    """
    Returns:
      - query_en: English query used for embeddings/retrieval/LLM
      - query_ja: Japanese query for display (empty if original was English)
      - original_lang: 'ja' or 'en'
    """
    q = (user_query or "").strip()
    if not q:
        return {"query_en": "", "query_ja": "", "original_lang": "en"}

    if detect_japanese(q):
        # Japanese query: keep original Japanese, translate to English for processing
        q_ja = q
        q_en = ollama_translate_text(q, "English")
        return {"query_en": q_en.strip(), "query_ja": q_ja.strip(), "original_lang": "ja"}
    else:
        # English query: use directly, no need for Japanese version
        q_en = q
        return {"query_en": q_en.strip(), "query_ja": "", "original_lang": "en"}


def score_to_confidence(score: float) -> float:
    """
    Cosine similarity (0..1) -> 0..100 confidence proxy.
    """
    s = max(0.0, min(1.0, float(score)))
    return 100.0 * s


# =========================
# Unified bilingual answer functions (BACKEND)
# =========================

def answer_main_bilingual(question: str) -> Dict[str, Any]:
    """
    Main GRAG (Neo4j) bilingual pipeline:
      - If Japanese query: Translate query -> EN, retrieve, generate EN answer, translate back -> JA
      - If English query: Process directly in EN, no translation needed
    Returns a structured dict for any frontend.
    """
    q = prepare_bilingual_query(question)
    q_en = q["query_en"]
    q_ja = q["query_ja"]
    original_lang = q["original_lang"]

    if not q_en:
        return {"ok": False, "reason": "empty_query", "query_en": q_en, "query_ja": q_ja}

    embedder = Embedder(str(CONFIG["EMBED_MODEL"]))
    llm = OllamaAnswerLLM()

    neo = Neo4jCore(
        uri=str(CONFIG["NEO4J_URI"]),
        user=str(CONFIG["NEO4J_USER"]),
        password=str(CONFIG["NEO4J_PASSWORD"]),
        database=CONFIG.get("NEO4J_DATABASE"),
    )

    try:
        retrieved = hybrid_retrieve(neo, embedder, q_en)
    finally:
        neo.close()

    if not retrieved:
        # No answer rule: do not generate answer if context is empty/below threshold
        msg_en = "[NO_ANSWER] Retrieved context is empty or below relevance threshold."
        # Only translate message if original query was Japanese
        msg_ja = ollama_translate_text(msg_en, "Japanese") if original_lang == "ja" else ""
        return {
            "ok": False,
            "reason": "no_context",
            "query_en": q_en,
            "query_ja": q_ja,
            "message_en": msg_en,
            "message_ja": msg_ja,
            "retrieved": [],
            "answer_en": "",
            "answer_ja": "",
        }

    context = format_context(retrieved)
    answer_en = llm.generate(context=context, question=q_en)

    # Only translate answer back if original query was in Japanese
    answer_ja = ollama_translate_text(answer_en, "Japanese") if original_lang == "ja" else ""

    retrieved_rows = []
    for r in retrieved:
        retrieved_rows.append({
            "document_name": r.document_name,
            "page_no": r.page_no,
            "chunk_index": r.chunk_index,
            "score": float(r.score),
            "confidence_proxy_pct": score_to_confidence(float(r.score)),
            "translated_text": r.translated_text,
        })

    return {
        "ok": True,
        "reason": "",
        "query_en": q_en,
        "query_ja": q_ja,
        "answer_en": answer_en,
        "answer_ja": answer_ja,
        "retrieved": retrieved_rows,
    }


def answer_isolated_bilingual(question: str) -> Dict[str, Any]:
    """
    Isolated RAG bilingual pipeline:
      - If Japanese query: Translate query -> EN, OCR+translate, retrieve, generate EN answer, translate back -> JA
      - If English query: Process directly in EN, no translation needed
    Returns a structured dict for any frontend.
    """
    q = prepare_bilingual_query(question)
    q_en = q["query_en"]
    q_ja = q["query_ja"]
    original_lang = q["original_lang"]

    if not q_en:
        return {"ok": False, "reason": "empty_query", "query_en": q_en, "query_ja": q_ja}

    embedder = Embedder(str(CONFIG["EMBED_MODEL"]))
    llm = OllamaAnswerLLM()

    chunks = isolated_build_chunks_from_docs(
        doc_dir=str(CONFIG["ISOLATED_DOCS_DIR"]),
        dpi=int(CONFIG.get("PDF_RENDER_DPI", 300)),
        embedder=embedder,
    )


    retrieved_iso = isolated_vector_retrieve(chunks, embedder, q_en)

    if not retrieved_iso:
        msg_en = "[NO_ANSWER] Retrieved context is empty or below relevance threshold."
        # Only translate message if original query was Japanese
        msg_ja = ollama_translate_text(msg_en, "Japanese") if original_lang == "ja" else ""
        return {
            "ok": False,
            "reason": "no_context",
            "query_en": q_en,
            "query_ja": q_ja,
            "message_en": msg_en,
            "message_ja": msg_ja,
            "retrieved": [],
            "answer_en": "",
            "answer_ja": "",
        }

    context = format_isolated_context(retrieved_iso)
    answer_en = llm.generate(context=context, question=q_en)

    # Only translate answer back if original query was in Japanese
    answer_ja = ollama_translate_text(answer_en, "Japanese") if original_lang == "ja" else ""

    retrieved_rows = []
    for r in retrieved_iso:
        retrieved_rows.append({
            "document_name": r.document_name,
            "page_no": r.page_no,
            "chunk_index": r.chunk_index,
            "score": float(r.score),
            "confidence_proxy_pct": score_to_confidence(float(r.score)),
            "translated_text": r.translated_text,
        })

    return {
        "ok": True,
        "reason": "",
        "query_en": q_en,
        "query_ja": q_ja,
        "answer_en": answer_en,
        "answer_ja": answer_ja,
        "retrieved": retrieved_rows,
    }

# -------------------------
# CLI
# -------------------------
def parse_args() -> argparse.Namespace:
    p = argparse.ArgumentParser(description="CORE GRAG + preprocess + isolated")
    sub = p.add_subparsers(dest="cmd", required=True)

    # PART 1
    sub.add_parser("preprocess", help="PDF -> OCR+translate (Qwen2.5-VL via Ollama) -> processed_json/")

    # PART 2 (existing)
    sub.add_parser("ingest", help="Ingest JSON from processed_json/ into Neo4j")
    pq = sub.add_parser("query", help="Main GRAG query (Neo4j + Mistral)")
    pq.add_argument("question", type=str)

    # PART 3
    pi = sub.add_parser("isolated", help="Isolated RAG over isolated_docs/ PDFs (no Neo4j)")
    pi.add_argument("question", type=str)

    # Optional runtime overrides (do not remove existing functionality)
    p.add_argument("--neo4j-uri", type=str, default=None)
    p.add_argument("--neo4j-user", type=str, default=None)
    p.add_argument("--neo4j-password", type=str, default=None)
    p.add_argument("--neo4j-db", type=str, default=None)
    p.add_argument("--embed-model", type=str, default=None)
    p.add_argument("--ollama-url", type=str, default=None)
    p.add_argument("--ollama-vision-model", type=str, default=None)
    p.add_argument("--ollama-answer-model", type=str, default=None)
    p.add_argument("--input-docs", type=str, default=None)
    p.add_argument("--processed-json", type=str, default=None)
    p.add_argument("--isolated-docs", type=str, default=None)

    return p.parse_args()


def main() -> None:
    args = parse_args()

    # Apply optional overrides (keeps config-in-code while allowing runtime changes)
    if args.neo4j_uri:
        CONFIG["NEO4J_URI"] = args.neo4j_uri
    if args.neo4j_user:
        CONFIG["NEO4J_USER"] = args.neo4j_user
    if args.neo4j_password:
        CONFIG["NEO4J_PASSWORD"] = args.neo4j_password
    if args.neo4j_db:
        CONFIG["NEO4J_DATABASE"] = args.neo4j_db
    if args.embed_model:
        CONFIG["EMBED_MODEL"] = args.embed_model
    if args.ollama_url:
        CONFIG["OLLAMA_BASE_URL"] = args.ollama_url
    if args.ollama_vision_model:
        CONFIG["OLLAMA_VISION_MODEL"] = args.ollama_vision_model
    if args.ollama_answer_model:
        CONFIG["OLLAMA_ANSWER_MODEL"] = args.ollama_answer_model
    if args.input_docs:
        CONFIG["INPUT_DOCS_DIR"] = args.input_docs
    if args.processed_json:
        CONFIG["PROCESSED_JSON_DIR"] = args.processed_json
        CONFIG["JSON_DIR"] = args.processed_json  # keep ingest aligned with processed_json/
    if args.isolated_docs:
        CONFIG["ISOLATED_DOCS_DIR"] = args.isolated_docs

    # preprocess and isolated do not require Neo4j, so only initialize when needed
    if args.cmd == "preprocess":
        preprocess_pdfs_to_json(
            input_dir=str(CONFIG["INPUT_DOCS_DIR"]),
            output_dir=str(CONFIG["PROCESSED_JSON_DIR"]),
            dpi=int(CONFIG["PDF_RENDER_DPI"]),
        )
        return

    if args.cmd == "isolated":
        embedder = Embedder(str(CONFIG["EMBED_MODEL"]))
        llm = OllamaAnswerLLM()

        chunks = isolated_build_chunks_from_pdfs(
            pdf_dir=str(CONFIG["ISOLATED_DOCS_DIR"]),
            dpi=int(CONFIG["PDF_RENDER_DPI"]),
            embedder=embedder,
        )
        retrieved = isolated_vector_retrieve(chunks, embedder, args.question)

        # Anti-hallucination rule: if retrieved context is empty/below threshold, DO NOT answer.
        if not retrieved:
            print("[NO_ANSWER] Retrieved context is empty or below relevance threshold.")
            return

        context = format_isolated_context(retrieved)
        answer = llm.generate(context=context, question=args.question)
        print(answer)
        return

    # Main GRAG commands use Neo4j
    neo = Neo4jCore(
        uri=str(CONFIG["NEO4J_URI"]),
        user=str(CONFIG["NEO4J_USER"]),
        password=str(CONFIG["NEO4J_PASSWORD"]),
        database=CONFIG["NEO4J_DATABASE"],
    )

    try:
        if args.cmd == "ingest":
            # Required behavior: ingest reads JSON from processed_json/
            json_paths = sorted(glob.glob(os.path.join(str(CONFIG["JSON_DIR"]), str(CONFIG["JSON_GLOB"]))))
            if not json_paths:
                raise ValueError(f"No JSON files found in {CONFIG['JSON_DIR']} with pattern {CONFIG['JSON_GLOB']}")
            embedder = Embedder(str(CONFIG["EMBED_MODEL"]))
            ingest_json_files(neo, embedder, json_paths)

        elif args.cmd == "query":
            embedder = Embedder(str(CONFIG["EMBED_MODEL"]))
            retrieved = hybrid_retrieve(neo, embedder, args.question)

            # Anti-hallucination: if context empty/below threshold, DO NOT answer.
            if not retrieved:
                print("[NO_ANSWER] Retrieved context is empty or below relevance threshold.")
                return

            context = format_context(retrieved)
            llm = OllamaAnswerLLM()
            answer = llm.generate(context=context, question=args.question)
            print(answer)

        else:
            raise ValueError(f"Unknown command: {args.cmd}")

    finally:
        neo.close()


if __name__ == "__main__":
    main()
