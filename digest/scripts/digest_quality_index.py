#!/usr/bin/env python3
"""Index and retrieve quality corpus fragments; validate block text against gold/bad."""

from __future__ import annotations

import json
import os
import re
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

HERMES_HOME = Path(__file__).resolve().parents[2]
CORPUS_ROOT = HERMES_HOME / "digest" / "quality_corpus"
MANIFEST_PATH = CORPUS_ROOT / "manifest.yaml"
INDEX_PATH = HERMES_HOME / "digest" / "runtime" / "quality_corpus_index.json"


def _token_set(text: str) -> set[str]:
    return set(re.findall(r"[а-яёa-z]{4,}", (text or "").lower()))


def _jaccard(a: set[str], b: set[str]) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def load_manifest() -> list[dict[str, Any]]:
    if not MANIFEST_PATH.is_file():
        return []
    try:
        import yaml

        doc = yaml.safe_load(MANIFEST_PATH.read_text(encoding="utf-8"))
        entries = doc.get("entries") if isinstance(doc, dict) else []
        return entries if isinstance(entries, list) else []
    except Exception:
        return []


def load_corpus_entries() -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for entry in load_manifest():
        if not isinstance(entry, dict):
            continue
        rel = str(entry.get("path") or "").strip()
        if not rel:
            continue
        path = CORPUS_ROOT / rel
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8").strip()
        out.append(
            {
                "id": str(entry.get("id") or path.stem),
                "region_id": str(entry.get("region_id") or ""),
                "quality": str(entry.get("quality") or "gold"),
                "text": text,
                "tags": entry.get("tags") or [],
            }
        )
    return out


def _embed_text(text: str) -> list[float] | None:
    base = os.environ.get("HERMES_EMBEDDING_BASE_URL", "http://127.0.0.1:8092/v1").rstrip("/")
    model = os.environ.get("HERMES_EMBEDDING_MODEL", "text-embedding-mxbai-embed-large-v1")
    url = f"{base}/embeddings"
    payload = json.dumps({"model": model, "input": (text or "")[:8000]}).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=float(os.environ.get("HERMES_EMBEDDING_TIMEOUT_SEC", "20"))) as resp:
            body = json.loads(resp.read().decode("utf-8"))
        data = body.get("data") or []
        if data and isinstance(data[0], dict):
            emb = data[0].get("embedding")
            if isinstance(emb, list):
                return [float(x) for x in emb]
    except (urllib.error.URLError, urllib.error.HTTPError, json.JSONDecodeError, TimeoutError, ValueError):
        return None
    return None


def _cosine(a: list[float], b: list[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na = sum(x * x for x in a) ** 0.5
    nb = sum(y * y for y in b) ** 0.5
    if na == 0 or nb == 0:
        return 0.0
    return dot / (na * nb)


def build_index(*, use_embeddings: bool = True) -> dict[str, Any]:
    entries: list[dict[str, Any]] = []
    for row in load_corpus_entries():
        rec = dict(row)
        if use_embeddings:
            emb = _embed_text(rec["text"])
            if emb:
                rec["embedding"] = emb
        entries.append(rec)
    payload = {
        "version": 1,
        "entry_count": len(entries),
        "entries": entries,
    }
    INDEX_PATH.parent.mkdir(parents=True, exist_ok=True)
    INDEX_PATH.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return payload


def load_index() -> dict[str, Any]:
    if INDEX_PATH.is_file():
        try:
            return json.loads(INDEX_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            pass
    return build_index(use_embeddings=_truthy("DIGEST_QUALITY_INDEX_EMBEDDINGS", "1"))


def _truthy(name: str, default: str = "0") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def _global_style_any_region() -> bool:
    return _truthy("DIGEST_QUALITY_GLOBAL_STYLE_ANYREGION", "1")


def _region_match(entry_region: str, *, region_id: str, quality: str) -> bool:
    er = str(entry_region or "")
    rid = str(region_id or "")
    if not rid:
        return True
    if er in ("global", "*"):
        if quality == "bad":
            return True
        return _global_style_any_region()
    return er == rid


def _min_score_for_retrieval(*, for_examples: bool) -> float:
    if for_examples:
        try:
            return float(os.environ.get("DIGEST_QUALITY_STYLE_EXAMPLES_MIN_SCORE", "0.08"))
        except ValueError:
            return 0.08
    try:
        return float(os.environ.get("DIGEST_QUALITY_RETRIEVE_MIN_SCORE", "0.15"))
    except ValueError:
        return 0.15


def retrieve_similar(
    text: str,
    *,
    region_id: str,
    quality: str = "gold",
    top_k: int = 2,
    min_score: float | None = None,
    for_examples: bool = False,
) -> list[dict[str, Any]]:
    index = load_index()
    candidates = [
        e
        for e in index.get("entries") or []
        if isinstance(e, dict)
        and e.get("quality") == quality
        and _region_match(str(e.get("region_id") or ""), region_id=region_id, quality=quality)
    ]
    if not candidates:
        return []
    threshold = min_score if min_score is not None else _min_score_for_retrieval(for_examples=for_examples)
    query_emb = _embed_text(text) if _truthy("DIGEST_QUALITY_INDEX_EMBEDDINGS", "1") else None
    q_tokens = _token_set(text)
    scored: list[tuple[float, dict[str, Any]]] = []
    for entry in candidates:
        emb = entry.get("embedding")
        if query_emb and isinstance(emb, list):
            score = _cosine(query_emb, emb)
        else:
            score = _jaccard(q_tokens, _token_set(str(entry.get("text") or "")))
        scored.append((score, entry))
    scored.sort(key=lambda x: -x[0])
    return [e for s, e in scored[:top_k] if s >= threshold]


def _rag_severity() -> str:
    return os.environ.get("DIGEST_QUALITY_RAG_SEVERITY", "warn").strip().lower()


def validate_block_against_corpus(
    text: str,
    region_id: str,
    *,
    min_gold_similarity: float | None = None,
    max_bad_similarity: float | None = None,
    severity: str | None = None,
) -> tuple[bool, list[str]]:
    """
    Validate prose against quality corpus. Returns (ok, alerts).
    Disabled when DIGEST_QUALITY_RAG_VALIDATE=0.
  severity: warn (default) | block — block fails validation when alerts present.
    """
    if not _truthy("DIGEST_QUALITY_RAG_VALIDATE", "1"):
        return True, []
    sev = (severity or _rag_severity()).lower()
    alerts: list[str] = []
    try:
        min_gold = float(
            min_gold_similarity
            if min_gold_similarity is not None
            else os.environ.get("DIGEST_QUALITY_MIN_GOLD_SIM", "0.12")
        )
        max_bad = float(
            max_bad_similarity
            if max_bad_similarity is not None
            else os.environ.get("DIGEST_QUALITY_MAX_BAD_SIM", "0.55")
        )
    except ValueError:
        min_gold, max_bad = 0.12, 0.55

    gold = retrieve_similar(text, region_id=region_id, quality="gold", top_k=1)
    bad = retrieve_similar(text, region_id=region_id, quality="bad", top_k=3)

    if gold:
        q_tokens = _token_set(text)
        g_score = _jaccard(q_tokens, _token_set(str(gold[0].get("text") or "")))
        emb = gold[0].get("embedding")
        q_emb = _embed_text(text)
        if q_emb and isinstance(emb, list):
            g_score = max(g_score, _cosine(q_emb, emb))
        if g_score < min_gold and len(text) > 200:
            alerts.append(f"low_gold_similarity:{region_id}:{g_score:.2f}")

    for entry in bad:
        b_tokens = _token_set(str(entry.get("text") or ""))
        b_score = _jaccard(_token_set(text), b_tokens)
        if b_score >= max_bad:
            alerts.append(f"matches_bad_corpus:{entry.get('id')}:{b_score:.2f}")

    if _truthy("DIGEST_QUALITY_STYLE_REFERENCE_VALIDATE", "0"):
        try:
            min_style = float(os.environ.get("DIGEST_QUALITY_MIN_STYLE_REF_SIM", "0.05"))
        except ValueError:
            min_style = 0.05
        style = retrieve_similar(text, region_id=region_id, quality="style_reference", top_k=1)
        if style and len(text) > 120:
            s_score = _jaccard(_token_set(text), _token_set(str(style[0].get("text") or "")))
            emb = style[0].get("embedding")
            q_emb = _embed_text(text)
            if q_emb and isinstance(emb, list):
                s_score = max(s_score, _cosine(q_emb, emb))
            if s_score < min_style:
                alerts.append(f"low_style_reference_similarity:{region_id}:{s_score:.2f}")

    ok = len(alerts) == 0
    if alerts and sev == "block":
        return False, alerts
    if alerts and sev == "warn":
        return True, alerts
    return ok, alerts


_PILOT_RAG_BLOCK_REGIONS = frozenset({"ukraine_line", "middle_east", "africa"})


def validate_theses_bundle(
    theses: list[str],
    region_id: str,
    *,
    severity: str | None = None,
) -> tuple[bool, list[str]]:
    combined = "\n\n".join(t for t in theses if t.strip())
    sev = severity or _rag_severity()
    if sev == "block" and region_id not in _PILOT_RAG_BLOCK_REGIONS:
        sev = "warn"
    return validate_block_against_corpus(combined, region_id, severity=sev)


def quality_corpus_version() -> str:
    entries = load_manifest()
    counts: dict[str, int] = {}
    for e in entries:
        if not isinstance(e, dict):
            continue
        q = str(e.get("quality") or "unknown")
        counts[q] = counts.get(q, 0) + 1
    parts = ",".join(f"{k}={v}" for k, v in sorted(counts.items()))
    return f"v1:{len(entries)}:{parts}"


def main() -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Quality corpus index utilities")
    parser.add_argument("--rebuild", action="store_true", help="Rebuild quality_corpus_index.json")
    parser.add_argument("--no-embeddings", action="store_true")
    args = parser.parse_args()
    if args.rebuild:
        payload = build_index(use_embeddings=not args.no_embeddings)
        print(json.dumps({"entry_count": payload.get("entry_count"), "path": str(INDEX_PATH)}, ensure_ascii=False))
        return 0
    print(quality_corpus_version())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
