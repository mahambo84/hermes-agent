#!/usr/bin/env python3
"""Generate terminology draft YAML from author docx (manual merge required)."""

from __future__ import annotations

import argparse
import re
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

import yaml

HERMES_HOME = Path(__file__).resolve().parents[2]
DOCX = HERMES_HOME / "digest/docs/author_requirements/Рекомендации по устранению терминологических ошибок.docx"
OUT = HERMES_HOME / "digest/docs/author_requirements/terminology_draft.yaml"


def docx_text(path: Path) -> str:
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    root = ET.fromstring(zipfile.ZipFile(path).read("word/document.xml"))
    return "\n".join(
        "".join(t.text or "" for t in p.iter(f"{ns}t"))
        for p in root.iter(f"{ns}p")
        if any(t.text for t in p.iter(f"{ns}t"))
    )


def extract_pairs(text: str) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("-"):
            continue
        body = line.lstrip("- ").strip().rstrip(";")
        for sep in ["(надо:", ", надо:"]:
            if sep in body:
                left, right = body.split(sep, 1)
                wrong = left.strip().rstrip(",").strip()
                right = re.split(r"\s*,\s*но\s*:", right.rstrip(")").strip(), maxsplit=1)[0].strip()
                if wrong and right and len(right) < 100:
                    out.append({"wrong": wrong, "right": right, "status": "draft_review"})
                break
    return out


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--docx", default=str(DOCX))
    parser.add_argument("--output", default=str(OUT))
    args = parser.parse_args()
    text = docx_text(Path(args.docx))
    pairs = extract_pairs(text)
    payload = {
        "source": str(Path(args.docx).name),
        "note": "Не применять автоматически. Переносить в terminology_guidelines вручную.",
        "draft_pairs": pairs,
    }
    Path(args.output).write_text(
        yaml.safe_dump(payload, allow_unicode=True, sort_keys=False),
        encoding="utf-8",
    )
    print(f"wrote {len(pairs)} draft pairs -> {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
