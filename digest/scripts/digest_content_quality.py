#!/usr/bin/env python3
"""Детерминированное качество текста: регионы, мульти-тезисы, язык, запевка, дедуп."""

from __future__ import annotations

import os
import re
from datetime import datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

RegionId = str

# * Региональные маркеры для классификации абзацев и разбиения склеенных тезисов.
REGION_MARKER_PATTERNS: dict[RegionId, tuple[str, ...]] = {
    "ukraine": (
        r"\bукраин",
        r"\bвсу\b",
        r"\bвс\s*рф\b",
        r"\bзеленск",
        r"\bкиев",
        r"\bхарьков",
        r"\bлуганск",
        r"\bдонбасс",
        r"\bстаробель",
        r"\bстаробиль",
        r"\bрубикон",
        r"\bлукашенко",
        r"\bбеларус",
        r"\bсибига",
        r"\bтихановск",
        r"\bukraine\b",
    ),
    "middle_east": (
        r"\bгаз[аы]",
        r"\bизраил",
        r"\bпалестин",
        r"\bиран",
        r"\bтегеран",
        r"\bсирия",
        r"\bсири",
        r"\bливан",
        r"\bхезболл",
        r"\bхамас",
        r"\bхадж",
        r"\bмекк",
        r"\bдняо\b",
        r"\bgaza\b",
        r"\bisrael\b",
        r"\biran\b",
    ),
    "europe": (
        r"\bевроп",
        r"\bевросоюз",
        r"\bнато\b",
        r"\bвеликобритан",
        r"\bбритан",
        r"\bфранц",
        r"\bгерман",
        r"\bгамбург",
        r"\bганновер",
        r"\bмолдов",
        r"\bсловак",
        r"\bфицо",
        r"\bмерц",
        r"\bмакрон",
        r"\bнорвег",
        r"\bсикорск",
        r"\bфицо",
        r"\beu\b",
        r"\bnato\b",
        r"\bmoldova\b",
    ),
    "asia": (
        r"\bкитай",
        r"\bяпон",
        r"\bтайван",
        r"\bкоре",
        r"\bафган",
        r"\bиндия",
        r"\bпакистан",
        r"\bтихоокеан",
        r"\bпекин",
        r"\bтокио",
        r"\bбаллист",
        r"\bракетн\w+\s+шах",
        r"\bстартов\w+\s+площад",
    ),
    "africa": (
        r"\bафрик",
        r"\bэбола",
        r"\bконго",
        r"\bсудан",
        r"\bэфиоп",
        r"\bниgeri",
        r"\bгana\b",
        r"\bюжн\w*\s+африк",
        r"\bafrica\s+cdc",
        r"\bцентр.*контрол.*заболев",
    ),
    "usa_nato": (
        r"\bнато\b",
        r"\bальянс",
        r"\bпентагон",
        r"\bконгресс",
    ),
}

# * Сюжеты США / внутренняя РФ — не в пилотные блоки «Европа»/«Украина»/БВ.
_USA_MARKERS = (
    r"\bгрин-карт",
    r"\buscis\b",
    r"\bфедеральн\w+\s+резерв",
    r"\bкеvin\s+warsh\b",
    r"\bкевин\w+\s+уорш",
    r"\bтрамп\w*",
    r"\bspacex\b",
    r"\bstarship\b",
)
_RUSSIA_INTERNAL_MARKERS = (
    r"\bсобянин",
    r"\bмоскв",
    r"\bнебензя",
    r"\bкремл",
)

_MILITARY_HINTS = re.compile(
    r"\b(всу|вс\s*рф|удар|дрон|обстрел|фронт|оккуп|военн|перемири|совбез|"
    r"бпла|ракет|артиллер|наступлен|эскалац)\w*",
    re.I,
)

_PLACEHOLDER_PARA = re.compile(
    r"^(?:Событие связано с|Спецпредставитель .{0,80} опубликовал/?репостнул)",
    re.I | re.M,
)

_DELEGATE_FAILURE_RE = re.compile(
    r"отсутствуют факты|исходный материал|формирования вывода|"
    r"требуется предоставить исходный",
    re.I,
)

_ASIA_PACIFIC_IN_ME_RE = re.compile(
    r"китай|япон|тайван|коре|тихоокеан|ядерн\w+\s+ракет\w+\s+шах|"
    r"баллист\w+\s+ракет|стартов\w+\s+площад",
    re.I,
)

_FOREIGN_REGION_IN_AFRICA_RE = re.compile(
    r"событиями в украине|деятельность на ближн\w+\s+восток",
    re.I,
)


def is_delegate_failure_paragraph(text: str) -> bool:
    return bool(_DELEGATE_FAILURE_RE.search(text or ""))

# * Обязательная русификация частых англицизмов из первичных цитат.
_LOANWORD_REPLACEMENTS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\boutright\b", re.I), "окончательно"),
    (re.compile(r"\bUSCIS\b"), "миграционной службы США"),
    (re.compile(r"\bapprehended\b", re.I), "задержаны"),
    (re.compile(r"\bdisruptions\b", re.I), "сбои"),
    (re.compile(r"\bdisruption\b", re.I), "сбой"),
    (re.compile(r"\bEuronews\b", re.I), "Euronews"),
    (re.compile(r"\bShahed-136\b", re.I), "Shahed-136"),
    (re.compile(r"\bGarpiya-A1\b", re.I), "Garpiya-A1"),
    (re.compile(r"\bне\s+imminent\b", re.I), "не ожидается в ближайшее время"),
    (re.compile(r"\bnot\s+imminent\b", re.I), "не ожидается в ближайшее время"),
    (re.compile(r"\bimminent\b", re.I), "ближайшего"),
    (re.compile(r"\bимминент\w*\b", re.I), "ближайшего"),
    (re.compile(r"\bне\s+близкого\b", re.I), "не ожидается в ближайшее время"),
    (re.compile(r"\bоб\s+близкого\b", re.I), "о скором"),
    (re.compile(r"\bdeal\b", re.I), "сделка"),
    (re.compile(r"\bceasefire\b", re.I), "перемирие"),
)

# * Шаблонные «аналитические» фразы без факта — убираем из абзацев.
_BOILERPLATE_SENTENCE_RE = re.compile(
    r"^(?:Событие|Инцидент)\s+(?:отражает|происходит|имеет|классифицируется)|"
    r"^Это изменение отражает|^Региональная напряженность усугубляет|"
    r"требует анализа последствий(?:\s+для\s+[^.]+)?\.?$|"
    r"на фоне напряжённой ситуации[^.]*требует|"
    r"^Военный конфликт на Ближнем Востоке, связанный с Ираном, представляет прямую угрозу",
    re.I,
)

_NARRATIVE_CONNECTORS: tuple[str, ...] = (
    "При этом",
    "В то же время",
    "На этом фоне",
    "Одновременно",
    "Вместе с тем",
    "Кроме того",
    "Параллельно",
)

_ROLE_AFTER_PERIOD_RE = re.compile(
    r"([.!?]\s+)(глава киевского режима|министр экономики|министр иностранных дел|"
    r"президент сша|президент сша)",
    re.I,
)

_VERIFICATION_PREFIX_RE = re.compile(
    r"^(?:по данным мониторинга[;,.]?\s*)?"
    r"(?:требует верификации[;,.]?\s*)+",
    re.I | re.M,
)

_VERIFICATION_INLINE_RE = re.compile(
    r"по данным мониторинга[;,.]?\s*требует верификации[;,.]?\s*",
    re.I,
)

_LLM_META_PARA_RE = re.compile(
    r"^(?:основные смысловые блоки включают|semantic blocks|payload\s*[:{])",
    re.I | re.M,
)

_LLM_META_LIST_RE = re.compile(
    r"включают:\s*\d+\)",
    re.I,
)

_RF_CONCLUSION_TAIL_RE = re.compile(
    r"(?:\n\s*|\.\s+)(?:заключение по интересам рф|заключение по интересам россии|заключение:)\s*:?\s*",
    re.I,
)

_AFRICA_HUMANITARIAN_RE = re.compile(
    r"эбола|голод|гуманитар|воз\b|cdc|africa\s+cdc|саудан|южн\w*\s+африк|"
    r"конго|уганд|саэл|famine|ebola|sudan|south\s+africa|эпидемиолог",
    re.I,
)

_LIFESTYLE_RE = re.compile(
    r"\b(загар|ультрафиолет|уф-индекс|солнцезащитн|оставили (?:детей|мальчик)|"
    r"премия|концерт|фестиваль|голливуд|археолог\w*|"
    r"миллион\w*\s+лет\s+назад|plos\s+one|groundbreaking)\b",
    re.I,
)

_DISCOURSE_STARTER_RE = re.compile(
    r"^(?:при этом|в то же время|на этом фоне|одновременно|вместе с тем|таким образом|"
    r"однако|кроме того|в частности|в свою очередь|тем не менее|также)\b[,:]?\s*",
    re.I,
)

_INLINE_DATE_LINE_RE = re.compile(r"^\d{1,2}\.\d{1,2}\s*\(мск\)\s*$", re.I)

_WEEKDAY_DATE_ONLY_RE = re.compile(
    r"^(?:понедельник|вторник|среда|четверг|пятница|суббота|воскресенье),?\s+"
    r"\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|"
    r"октября|ноября|декабря)\s+\d{4}\s+(?:г\.?|года),?\s*(?:\d{1,2}:\d{2})?\s*(?:\(\s*мск\s*\))?\s*$",
    re.I,
)

_RU_MONTH_GENITIVE: dict[int, str] = {
    1: "января",
    2: "февраля",
    3: "марта",
    4: "апреля",
    5: "мая",
    6: "июня",
    7: "июля",
    8: "августа",
    9: "сентября",
    10: "октября",
    11: "ноября",
    12: "декабря",
}

_BRIDGE_MAX_CHARS = 280

_RU_CARDINAL_PEOPLE: dict[int, str] = {
    1: "один человек",
    2: "два человека",
    3: "три человека",
    4: "четыре человека",
    5: "пять человек",
    6: "шесть человек",
    7: "семь человек",
    8: "восемь человек",
    9: "девять человек",
    10: "десять человек",
}

_BRIDGE_PARA_RE = re.compile(
    r"(внимание смещается|выпуск завершается|"
    r"на фоне динамики в блоке|на фоне событий в блоке)",
    re.I,
)

def _composition_rules_version() -> str:
    try:
        from digest_rules_registry import composition_rules_version  # noqa: WPS433

        return composition_rules_version()
    except ImportError:
        return "v11"


COMPOSITION_RULES_VERSION = _composition_rules_version()

REGION_HUMAN_LABELS: dict[str, str] = {
    "ukraine_line": "Украина",
    "ukraine": "Украина",
    "middle_east": "Ближний Восток",
    "usa_nato": "США и НАТО",
    "russia_internal": "Россия",
    "europe": "Европа",
    "cis": "СНГ",
    "asia": "Азия",
    "africa": "Африка",
    "north_america": "Северная Америка",
    "latin_america": "Латинская Америка",
    "oceania": "Океания",
    "other_world": "Прочее",
    "tails": "Прочее",
}

_NARROW_STORY_RE = re.compile(
    r"Sunil\s+Puniya|спал\s+в\s+каюте|26-летн\w+\s+Sunil",
    re.I,
)
_VAGUE_FILLER_RE = re.compile(
    r"в контексте глобальной безопасности|обсуждаются последствия для региональных|"
    r"обеспокоен\w*\s+ситуац(?:ией|ии)\s+и\s+призывает|"
    r"в\s+других\s+регионах\s+мира\s+обсуждается\s+усиление|"
    r"в\s+регионе\s+продолжается\s+напряжённость\s+вокруг\s+ирана\s+и\s+его\s+поддержки\s+прокси|"
    r"^Событие произошло\s+\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|"
    r"октября|ноября|декабря)\s+.*отражает\s+эскалацию|"
    r"это\s+событие\s+отражает|остаётся\s+зоной\s+напряжённости|"
    r"затрагиваются\s+ключевые\s+темы",
    re.I,
)
_ORPHAN_DEMONSTRATIVE_RE = re.compile(
    r"^Кремль\s+назвал\s+этот\s+акт",
    re.I | re.M,
)
_CROSS_REGION_IN_OTHER_WORLD_RE = re.compile(
    r"(?:британск\w*\s+ракет|uk\s+missile|storm\s+shadow)|"
    r"(?:ливан|израил|газа|палестин|иран|хезболл|хамас|набати)",
    re.I,
)
_TEMPLATE_EVENT_LEAD_RE = re.compile(
    r"^Событие произошло\s+\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|"
    r"сентября|октября|ноября|декабря)\s+.*(?:отражает|свидетельствует)",
    re.I,
)
_VAGUE_SITUATION_RE = re.compile(
    r"обеспокоен\w*\s+ситуац(?:ией|ии)(?:\s+и\s+призывает|\s*$)",
    re.I,
)
_VAGUE_DIGEST_RE = re.compile(
    r"ключевые события\s+\d+|сводка ночных ударов|мемом в соцсет|замен[аы]\s+бордюр",
    re.I,
)
_CORRUPT_PARAGRAPH_RE = re.compile(
    r"\)\s*из\s+представителе|С\.\s+Григорьев\)|\bиз\s+представителе\s*$",
    re.I,
)

_VAGUE_TV_RE = re.compile(
    r"государственн\w+\s+телеканал\w+.*показал\w*\s+изображен",
    re.I,
)
_EVENT_VERB_RE = re.compile(
    r"\b(подписал|заявил|произошл|уничтожен|нанес|открыл|погиб|введен|объявил|"
    r"атаковал|принял|согласовал|перестрелк|удар|санкц)\w*\b",
    re.I,
)

_UKRAINE_LINE_FORBIDDEN_RE = re.compile(
    r"\b(мали|сахел|аль-каид|африканск\w+\s+корпус)\b|"
    r"газпром.*транзит.*украин|евросоюз.*ассоциир",
    re.I,
)
_UKRAINE_CONFLICT_MARKERS_RE = re.compile(
    r"\b(украин|всу|вс\s*рф|зеленск|киев|донбасс|gripen|азов|оккуп|"
    r"брюссель.*украин|франц.*украин|посл\w*.*париж|мотострелков)\b",
    re.I,
)
_ASIA_PACIFIC_MARKERS_RE = re.compile(
    r"(?:азиатско[-\s]?тихоокеан|тихоокеанск|япон\w+\s+милитариз|ракет средней и меньшей дальности)",
    re.I,
)
_ORPHAN_DISCUSSION_PRONOUN_RE = re.compile(
    r"^В ходе обсуждения\s+(?:она|он|они)\s+затронул",
    re.I,
)
_EUROPE_SOFT_DOMESTIC_RE = re.compile(
    r"бакалаурат|бакалауреат|мэров|мэрии.*развивающ|возобновляемую энергетик|"
    r"таможенные пошлины на хранение батарей|оценку «10» по умолчанию|"
    r"мэр\s+париж|наследи\w*\s+предшественник|грегуар|gregoire",
    re.I,
)
_ASIA_BUREAUCRATIC_FILLER_RE = re.compile(
    r"официальное уведомление с результатами оценки безопасности продуктов",
    re.I,
)
_CJK_CHARS_RE = re.compile(r"[\u4e00-\u9fff\u3400-\u4dbf\uf900-\ufaff]+")

_TIE_PRIORITY: dict[RegionId, int] = {
    "ukraine": 3,
    "middle_east": 2,
    "europe": 1,
}

_PILOT_REGIONS: tuple[RegionId, ...] = ("europe", "ukraine", "middle_east")


def _truthy(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() in ("1", "true", "yes", "on")


def min_significance_for_block(mode: str | None = None) -> int:
    raw = os.environ.get("DIGEST_BLOCK_MIN_SIGNIFICANCE", "").strip()
    if raw:
        try:
            return max(1, min(10, int(raw)))
        except ValueError:
            pass
    if (mode or "").lower() == "weekly":
        return 3
    return 4


def max_events_per_block() -> int:
    raw = os.environ.get("DIGEST_BLOCK_MAX_EVENTS", "8").strip()
    try:
        return max(1, min(24, int(raw)))
    except ValueError:
        return 8


def keep_min_significance_for_block() -> int:
    """Events at or above this significance are never dropped by per-block cap."""
    raw = os.environ.get("DIGEST_BLOCK_KEEP_MIN_SIGNIFICANCE", "7").strip()
    try:
        return max(1, min(10, int(raw)))
    except ValueError:
        return 7


def assessment_base_id(news_id: str) -> str:
    """Normalize split variant ids (orchestrator __vN, explode __pN) to base event id."""
    nid = (news_id or "").strip()
    if not nid:
        return ""
    if "__v" in nid:
        return nid.rsplit("__v", 1)[0]
    if "__p" in nid:
        return nid.rsplit("__p", 1)[0]
    return nid


def group_assessment_variants(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Merge split assessment rows sharing split_from / base news_id into one pool entry."""
    if not _truthy("DIGEST_GROUP_ASSESSMENT_VARIANTS", "1"):
        return items
    buckets: dict[str, list[dict[str, Any]]] = {}
    order: list[str] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        nid = str(it.get("news_id") or "").strip()
        meta = it.get("pipeline_meta") if isinstance(it.get("pipeline_meta"), dict) else {}
        base = str(meta.get("split_from") or assessment_base_id(nid) or nid).strip()
        if not base:
            out_single = list(items)
            return out_single
        pb = str(it.get("publication_block") or it.get("primary_region") or "").strip()
        if not pb:
            try:
                from digest_oksm_classifier import classify_publication_block  # noqa: WPS433

                pb = classify_publication_block(it)
            except ImportError:
                pb = "other_world"
        bucket_key = f"{base}|{pb}"
        if bucket_key not in buckets:
            buckets[bucket_key] = []
            order.append(bucket_key)
        buckets[bucket_key].append(it)

    out: list[dict[str, Any]] = []
    for bucket_key in order:
        group = buckets[bucket_key]
        base = bucket_key.split("|", 1)[0]
        if len(group) == 1:
            out.append(group[0])
            continue
        group.sort(
            key=lambda x: (
                -int(x.get("significance_1_10", 0) or 0),
                str(x.get("news_id", "")),
            ),
        )
        for row in group:
            out.append(row)
    return out


def region_hits(text: str) -> dict[RegionId, int]:
    low = (text or "").lower()
    scores: dict[RegionId, int] = {rid: 0 for rid in _PILOT_REGIONS}
    for rid, patterns in REGION_MARKER_PATTERNS.items():
        for pat in patterns:
            if re.search(pat, low, re.I):
                scores[rid] = scores.get(rid, 0) + 1
                break
    return scores


def region_families_in_text(text: str) -> set[RegionId]:
    hits = region_hits(text)
    return {rid for rid, n in hits.items() if n > 0}


def forces_non_pilot_region(text: str) -> bool:
    low = (text or "").lower()
    for pat in _USA_MARKERS:
        if re.search(pat, low, re.I):
            return True
    for pat in _RUSSIA_INTERNAL_MARKERS:
        if re.search(pat, low, re.I):
            return True
    return False


def _assessment_source_url(item: dict[str, Any]) -> str:
    for key in ("source_url", "url", "link"):
        val = str(item.get(key) or "").strip()
        if val.startswith("http"):
            return val
    cites = item.get("citations")
    if isinstance(cites, list):
        for c in cites:
            if isinstance(c, dict):
                u = str(c.get("source_url") or c.get("url") or "").strip()
                if u.startswith("http"):
                    return u
    return ""


def is_telegram_multi_story_thesis(thesis: str, *, source_url: str = "") -> bool:
    """True when a single Telegram digest post bundles multiple independent stories."""
    text = (thesis or "").strip()
    if len(text) < 80:
        return False
    url = (source_url or "").lower()
    if "t.me/" not in url and not re.search(r"Ключевое\s+за|▪️", text, re.I):
        return False
    if re.search(r"Ключевое\s+за\s+\d{1,2}\s+(?:январ|феврал|март|апрел|ма[йя]|июн|июл|август|сентябр|октябр|ноябр|декабр)", text, re.I):
        return True
    if text.count("▪️") >= 1 and len(split_sentences(text)) >= 2:
        return True
    parts = [p.strip() for p in split_sentences(text) if len(p.strip()) >= 30]
    if len(parts) >= 3:
        return True
    if len(parts) >= 2 and forces_non_pilot_region(text):
        return True
    return False


def is_multi_topic_thesis(thesis: str) -> bool:
    """True when thesis clearly mixes two or more regional lines."""
    text = (thesis or "").strip()
    if len(text) < 50:
        return False
    families = region_families_in_text(text)
    if len(families) >= 2:
        return True
    if forces_non_pilot_region(text) and families:
        return True
    # * Несколько независимых предложений с разными гео-маркерами.
    parts = [p.strip() for p in split_sentences(text) if len(p.strip()) >= 25]
    if len(parts) < 2:
        return False
    part_families = [region_families_in_text(p) for p in parts]
    union: set[RegionId] = set()
    for fam in part_families:
        union |= fam
    if len(union) >= 2:
        return True
    if len(parts) >= 2 and forces_non_pilot_region(text):
        non_pilot_parts = sum(1 for p in parts if forces_non_pilot_region(p))
        pilot_parts = sum(1 for p in parts if region_families_in_text(p))
        return non_pilot_parts >= 1 and pilot_parts >= 1
    return False


_SENTENCE_DOT_MASK = "\uE000"


def _mask_non_sentence_dots(text: str) -> str:
    """Mask periods inside abbreviations so splitters do not break «2,29 млрд долл. на…»."""
    masked = text or ""
    patterns = (
        r"\b\d[\d\s.,]*(?:млн|млрд|тыс)\s+(?:долл|руб)\.",
        r"\b(?:NYT|WSJ|CNN|USD|EUR|FPV|AD|IRBM|SpaceX)\.",
        r"\b\d+\s*с\.г\.",
        r"\b[А-ЯЁ]\.\s*[А-ЯЁ]\.",
    )
    for pat in patterns:
        masked = re.sub(
            pat,
            lambda m: m.group(0).replace(".", _SENTENCE_DOT_MASK),
            masked,
            flags=re.I,
        )
    return masked


def _unmask_sentence_dots(text: str) -> str:
    return (text or "").replace(_SENTENCE_DOT_MASK, ".")


def split_sentences(text: str) -> list[str]:
    """Split prose into sentences without breaking currency and media abbreviations."""
    raw = re.sub(r"\s+", " ", (text or "").strip())
    if not raw:
        return []
    masked = _mask_non_sentence_dots(raw)
    parts = [
        _unmask_sentence_dots(p.strip())
        for p in re.split(r"(?<=[.!?…])\s+", masked)
        if p.strip()
    ]
    return parts


def split_thesis_sentences(thesis: str) -> list[str]:
    text = re.sub(r"\s+", " ", (thesis or "").strip())
    if not text:
        return []
    parts = [p.strip() for p in split_sentences(text) if len(p.strip()) >= 30]
    if len(parts) >= 2:
        return parts
    return [text] if text else []


def explode_multi_topic_items(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Split glued Telegram-style theses into separate assessable rows."""
    if not _truthy("DIGEST_EXPLODE_MULTI_TOPIC", "1"):
        return items
    out: list[dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        thesis = str(it.get("thesis") or "").strip()
        nid = str(it.get("news_id") or "").strip()
        src = _assessment_source_url(it)
        should_split = is_multi_topic_thesis(thesis) or is_telegram_multi_story_thesis(
            thesis,
            source_url=src,
        )
        if not should_split:
            out.append(it)
            continue
        parts = split_thesis_sentences(thesis)
        if len(parts) < 2:
            out.append(it)
            continue
        for idx, part in enumerate(parts):
            row = dict(it)
            row["thesis"] = part
            if nid:
                row["news_id"] = f"{nid}__p{idx}"
            meta = dict(row.get("pipeline_meta") or {}) if isinstance(row.get("pipeline_meta"), dict) else {}
            meta["split_from"] = nid
            meta["split_part"] = idx
            row["pipeline_meta"] = meta
            out.append(row)
    return out


def classify_primary_region_enhanced(item: dict[str, Any]) -> RegionId:
    """Delegate to OKSM publication block classifier when available."""
    try:
        from digest_oksm_classifier import classify_publication_block  # noqa: WPS433

        return classify_publication_block(item)
    except ImportError:
        pass
    parts = [
        str(item.get("thesis") or ""),
        str(item.get("title") or ""),
        " ".join(str(t) for t in (item.get("region_tags") or [])),
    ]
    text = " ".join(parts).lower()
    if not text.strip():
        return "other"
    if forces_non_pilot_region(text):
        ukr = region_hits(text).get("ukraine", 0)
        me = region_hits(text).get("middle_east", 0)
        if ukr == 0 and me == 0:
            return "other"
    scores = region_hits(text)
    if re.search(r"совет\s*безопасности|небензя|старобель|старобиль|всу\b", text, re.I):
        scores["ukraine"] = scores.get("ukraine", 0) + 2
    best_score = max(scores.get(rid, 0) for rid in _PILOT_REGIONS)
    if best_score <= 0:
        return "other"
    candidates = [(rid, scores.get(rid, 0)) for rid in _PILOT_REGIONS if scores.get(rid, 0) > 0]
    rid_best, _ = max(candidates, key=lambda t: (t[1], _TIE_PRIORITY.get(t[0], 0)))
    return rid_best


def strip_verification_boilerplate(text: str) -> str:
    """Remove publication verification prefixes from prose (metadata-only policy)."""
    if not text:
        return ""
    out = _VERIFICATION_INLINE_RE.sub("", text)
    parts = re.split(r"\n\s*\n", out.strip())
    cleaned: list[str] = []
    for part in parts:
        chunk = _VERIFICATION_PREFIX_RE.sub("", part.strip()).strip()
        if chunk:
            cleaned.append(chunk)
    return "\n\n".join(cleaned).strip()


def count_verification_prefixes(text: str) -> int:
    return len(_VERIFICATION_INLINE_RE.findall(text or "")) + len(
        _VERIFICATION_PREFIX_RE.findall(text or ""),
    )


def strip_llm_meta_paragraphs(text: str) -> str:
    parts = re.split(r"\n\s*\n", (text or "").strip())
    kept: list[str] = []
    for part in parts:
        chunk = part.strip()
        if not chunk:
            continue
        if _LLM_META_PARA_RE.search(chunk):
            continue
        if _LLM_META_LIST_RE.search(chunk) and len(chunk) < 600:
            continue
        if re.search(r"^\d+\)\s", chunk) and "включают" in chunk.lower():
            continue
        kept.append(chunk)
    return "\n\n".join(kept).strip()


def dedupe_block_heading(text: str, label: str) -> str:
    if not label or not text:
        return text or ""
    lines = text.splitlines()
    if len(lines) >= 2 and lines[0].strip().lower() == label.strip().lower():
        if lines[1].strip() == "" or lines[1].strip().lower() == label.strip().lower():
            return "\n".join(lines[2:]).strip() or text
    head = lines[0].strip() if lines else ""
    if head.lower() == label.strip().lower():
        return "\n".join(lines[1:]).strip()
    return text


def strip_rf_conclusion_from_text(text: str) -> str:
    m = _RF_CONCLUSION_TAIL_RE.search(text or "")
    if m:
        return (text or "")[: m.start()].strip()
    return (text or "").strip()


def strip_rf_conclusion_from_region_blocks(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        return payload
    for block in payload.get("blocks") or []:
        if not isinstance(block, dict):
            continue
        block["digest_text"] = strip_rf_conclusion_from_text(str(block.get("digest_text") or ""))
    return payload


def _soft_news_exclude_enabled() -> bool:
    return os.environ.get("DIGEST_SOFT_NEWS_EXCLUDE", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )


def _africa_humanitarian_eligible(thesis: str, sig: int) -> bool:
    if not _AFRICA_HUMANITARIAN_RE.search(thesis or ""):
        return False
    raw = os.environ.get("DIGEST_AFRICA_HUMANITARIAN_MIN_SIG", "3").strip()
    try:
        min_h = max(1, min(10, int(raw)))
    except ValueError:
        min_h = 5
    return sig >= min_h


def event_military_political_eligible(
    item: dict[str, Any],
    region_id: RegionId | None = None,
    *,
    mode: str | None = None,
) -> bool:
    """Exclude lifestyle/soft stories from military-political blocks."""
    thesis_early = str(item.get("thesis") or "")
    sig_early = int(item.get("significance_1_10", 0) or 0)
    if region_id == "africa" and _africa_humanitarian_eligible(thesis_early, sig_early):
        return True
    if region_id in ("tails", "other_world", "other"):
        thesis = str(item.get("thesis") or "")
        if _soft_news_exclude_enabled() and _LIFESTYLE_RE.search(thesis):
            if not _MILITARY_HINTS.search(thesis):
                return False
        if region_id == "tails":
            return True
        sig = int(item.get("significance_1_10", 0) or 0)
        min_sig = min_significance_for_block(mode)
        if sig >= min_sig + 2 and _MILITARY_HINTS.search(thesis):
            return True
        return sig >= max(min_sig + 2, 6) and _MILITARY_HINTS.search(thesis)
    thesis = str(item.get("thesis") or "")
    if _soft_news_exclude_enabled() and _LIFESTYLE_RE.search(thesis):
        if not _MILITARY_HINTS.search(thesis):
            return False
    sig = int(item.get("significance_1_10", 0) or 0)
    min_sig = min_significance_for_block(mode)
    if region_id in ("europe", "other_world", "cis", "oceania", "latin_america", "north_america"):
        if sig >= min_sig + 2:
            return True
        if _MILITARY_HINTS.search(thesis):
            return True
        return False
    if sig >= max(min_sig + 2, 6):
        return True
    if _MILITARY_HINTS.search(thesis):
        return True
    return sig >= min_sig and _MILITARY_HINTS.search(thesis)


def event_eligible_for_region_block(
    item: dict[str, Any],
    region_id: RegionId,
    *,
    mode: str | None = None,
) -> bool:
    """Filter soft/low-significance items out of military-political region blocks."""
    thesis = str(item.get("thesis") or "")
    sig = int(item.get("significance_1_10", 0) or 0)
    if region_id == "africa" and _africa_humanitarian_eligible(thesis, sig):
        return True
    if not event_military_political_eligible(item, region_id, mode=mode):
        return False
    if region_id in ("tails", "other"):
        return True
    thesis = str(item.get("thesis") or "")
    sig = int(item.get("significance_1_10", 0) or 0)
    min_sig = min_significance_for_block(mode)
    if sig >= min_sig:
        return True
    if _MILITARY_HINTS.search(thesis):
        return True
    from digest_region_classifier import classify_primary_region  # noqa: WPS433

    pr = classify_primary_region(item)
    if pr != region_id:
        return False
    return sig >= min_sig - 1 and _MILITARY_HINTS.search(thesis)


_RU_MONTHS = (
    "январ",
    "феврал",
    "март",
    "апрел",
    "мая",
    "май",
    "июн",
    "июл",
    "август",
    "сентябр",
    "октябр",
    "ноябр",
    "декабр",
)
_EXPLICIT_DATE_RE = re.compile(
    r"\b(\d{1,2})\s+(?:" + "|".join(_RU_MONTHS) + r")\w*\s+(\d{4})\b",
    re.I,
)


def _parse_window_hours() -> int:
    try:
        return max(1, int(os.environ.get("DIGEST_WINDOW_HOURS", "12")))
    except ValueError:
        return 12


def paragraph_has_stale_explicit_date(text: str, *, now_utc: datetime | None = None) -> bool:
    """True if prose mentions a calendar date clearly outside the digest window."""
    now = now_utc or datetime.now(timezone.utc)
    window = timedelta(hours=_parse_window_hours() + 6)
    for match in _EXPLICIT_DATE_RE.finditer(text or ""):
        day = int(match.group(1))
        year = int(match.group(2))
        month_word = match.group(0).lower()
        month = 1
        for idx, prefix in enumerate(_RU_MONTHS, start=1):
            if prefix in month_word:
                month = idx
                break
        try:
            mentioned = datetime(year, month, min(day, 28), tzinfo=timezone.utc)
        except ValueError:
            continue
        if now - mentioned > window:
            return True
    return False


def filter_stale_tail_events(
    events: list[dict[str, Any]],
    *,
    now_utc: datetime | None = None,
) -> list[dict[str, Any]]:
    """Drop tail-pool events outside publication window or with stale explicit dates."""
    now = now_utc or datetime.now(timezone.utc)
    window = timedelta(hours=_parse_window_hours() + 1)
    out: list[dict[str, Any]] = []
    for ev in events:
        if not isinstance(ev, dict):
            continue
        thesis = str(ev.get("thesis") or "")
        if paragraph_has_stale_explicit_date(thesis, now_utc=now):
            continue
        pub = str(ev.get("published_at") or ev.get("published") or "").strip()
        if pub:
            try:
                from email.utils import parsedate_to_datetime

                dt = parsedate_to_datetime(pub)
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=timezone.utc)
                if now - dt > window:
                    continue
            except (TypeError, ValueError, OverflowError):
                pass
        out.append(ev)
    return out


def citation_url_from_event(ev: dict[str, Any]) -> str:
    cites = ev.get("citations")
    if isinstance(cites, list):
        for cite in cites:
            if isinstance(cite, dict):
                url = str(cite.get("source_url") or "").strip()
                if url:
                    return url
    return str(ev.get("source_url") or "").strip()


def apply_block_paragraph_bindings(
    block: dict[str, Any],
    events: list[dict[str, Any]],
) -> None:
    """Attach paragraph_bindings and narrow events_used to paragraphs actually in the block."""
    text = str(block.get("digest_text") or "")
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paras or not events:
        return
    try:
        from digest_publish_format import MIN_SOURCE_PARAGRAPH_OVERLAP, _token_set  # noqa: WPS433
    except ImportError:
        return

    bindings: list[dict[str, Any]] = []
    used_ids: list[str] = []
    seen_nid: set[str] = set()
    pool = list(events)

    for para in paras[:6]:
        para_tokens = _token_set(para)
        best_ev: dict[str, Any] | None = None
        best_score = 0
        for ev in pool:
            thesis = str(ev.get("thesis") or "")
            score = len(para_tokens & _token_set(thesis))
            if score > best_score:
                best_score = score
                best_ev = ev
        if best_ev is None or best_score < MIN_SOURCE_PARAGRAPH_OVERLAP:
            continue
        nid = str(best_ev.get("news_id") or "").strip()
        url = citation_url_from_event(best_ev)
        if not nid or not url or nid in seen_nid:
            continue
        bindings.append(
            {
                "news_id": nid,
                "source_url": url,
                "thesis": str(best_ev.get("thesis") or "")[:500],
            }
        )
        used_ids.append(nid)
        seen_nid.add(nid)

    block["paragraph_bindings"] = bindings
    if used_ids:
        block["events_used"] = used_ids


def block_first_paragraph_source_overlap(block: dict[str, Any]) -> bool:
    """True when the first paragraph token-overlaps at least one binding thesis."""
    text = str(block.get("digest_text") or "")
    paras = [p.strip() for p in text.split("\n\n") if p.strip()]
    if not paras:
        return True
    bindings = block.get("paragraph_bindings")
    if not isinstance(bindings, list) or not bindings:
        return True
    try:
        from digest_publish_format import MIN_SOURCE_PARAGRAPH_OVERLAP, _token_set  # noqa: WPS433
    except ImportError:
        return True
    first_tokens = _token_set(paras[0])
    for row in bindings:
        if not isinstance(row, dict):
            continue
        thesis = str(row.get("thesis") or "")
        if len(first_tokens & _token_set(thesis)) >= MIN_SOURCE_PARAGRAPH_OVERLAP:
            return True
    return False


def expand_events_used(
    used: list[str],
    events: list[dict[str, Any]],
) -> list[str]:
    """Include variant_news_ids so source blocks list all contributing assessments."""
    out: list[str] = []
    seen: set[str] = set()
    for nid in used:
        s = str(nid).strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)
    if os.environ.get("DIGEST_SOURCES_STRICT", "1").strip().lower() in ("1", "true", "yes", "on"):
        return out
    event_by_id = {str(ev.get("news_id") or ""): ev for ev in events if ev.get("news_id")}
    for nid in list(out):
        ev = event_by_id.get(nid)
        if not isinstance(ev, dict):
            continue
        variant_ids = ev.get("variant_news_ids")
        if isinstance(variant_ids, list):
            for vid in variant_ids:
                s = str(vid).strip()
                if s and s not in seen:
                    seen.add(s)
                    out.append(s)
    return out


def filter_events_for_block(
    events: list[dict[str, Any]],
    region_id: RegionId,
    *,
    mode: str | None = None,
) -> list[dict[str, Any]]:
    kept = [e for e in events if event_eligible_for_region_block(e, region_id, mode=mode)]
    kept.sort(key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))))
    cap = max_events_per_block()
    keep_floor = keep_min_significance_for_block()
    protected = [e for e in kept if int(e.get("significance_1_10", 0) or 0) >= keep_floor]
    optional = [e for e in kept if int(e.get("significance_1_10", 0) or 0) < keep_floor]
    if len(protected) >= cap:
        return protected
    return protected + optional[: max(0, cap - len(protected))]


def human_block_label(region_id: str, label: str = "") -> str:
    """Map internal region id to reader-facing section title."""
    raw = (label or "").strip()
    if raw and not re.fullmatch(r"[a-z][a-z0-9_]*", raw):
        return raw
    return REGION_HUMAN_LABELS.get(str(region_id or "").strip(), raw or str(region_id))


def bridges_enabled() -> bool:
    """Inter-block bridges off by default (v6 editorial policy)."""
    raw = os.environ.get("DIGEST_BRIDGES_ENABLED", "0").strip().lower()
    return raw in ("1", "true", "yes", "on")


def spell_small_cardinals_in_text(text: str, *, max_n: int = 10) -> str:
    """Write 1–10 + «человек/человека» propisью (стиль сводки)."""
    out = text or ""

    def _repl_people(match: re.Match[str]) -> str:
        n = int(match.group(1))
        if n < 1 or n > max_n:
            return match.group(0)
        phrase = _RU_CARDINAL_PEOPLE.get(n)
        if not phrase:
            return match.group(0)
        return phrase

    out = re.sub(
        rf"\b([1-9]|10)\s+(?:человек|человека)\b",
        _repl_people,
        out,
        flags=re.I,
    )
    return out


def _apply_foreign_person_lexicon(text: str) -> str:
    """Иностранные персоны: должность + И.Фамилия (кроме РФ/Украины и уже инициализированных)."""
    pattern = re.compile(
        r"\b((?:президент|премьер-министр|министр(?:\s+иностранных\s+дел)?))\s+"
        r"((?!России|Украины|РФ|Российской\s+Федерации|Беларуси|Белоруссии)"
        r"[А-ЯЁ][а-яё]+(?:ии|ине|стан|аи|ии|у|ы|и|ии))\s+"
        r"([А-ЯЁ][а-яё]+(?:-[А-ЯЁ][а-яё]+)?)\s+([А-ЯЁ][а-яё-]+)\b",
        re.I,
    )

    def _repl(match: re.Match[str]) -> str:
        title, country, first, last = match.groups()
        if re.match(r"^[А-ЯЁ]\.", first):
            return match.group(0)
        low_last = last.lower()
        if low_last in ("зеленский", "зеленск", "путин", "лукашенко"):
            return match.group(0)
        initial = f"{first[0].upper()}.{last}"
        return f"{title.lower()} {country} {initial}"

    return pattern.sub(_repl, text)


def apply_topic_entity_lexicon(text: str, topic: str | None = None) -> str:
    """Apply region/topic entity naming overrides when context matches."""
    out = text or ""
    apply_syria = topic == "syria"
    if not apply_syria:
        try:
            from digest_rules_registry import syria_thesis_re  # noqa: WPS433

            pat = syria_thesis_re()
            apply_syria = bool(pat and pat.search(out))
        except ImportError:
            apply_syria = False
    if apply_syria:
        out = _apply_syria_entity_lexicon(out)
    return out


def _apply_syria_entity_lexicon(text: str) -> str:
    """Сирийские реалии и термины (syria_topic_style_policy / naming_policy)."""
    out = text or ""
    syria_ctx = bool(re.search(r"\b(?:сири|дамаск|сдс\b|асад|курд|хмеймим|дейр|ракк|хасек)", out, re.I))
    if not syria_ctx:
        try:
            from digest_rules_registry import syria_thesis_re  # noqa: WPS433

            pat = syria_thesis_re()
            syria_ctx = bool(pat and pat.search(out))
        except ImportError:
            pass
    if not syria_ctx:
        return out
    out = re.sub(
        r"\bпрезидент\s+США\s+Д\.?\s*Трамп\b",
        "администрация Д. Трампа",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\bпрезидент\s+США\s+Дональд\s+Трамп\b",
        "администрация Д. Трампа",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\b[Сс]ирийск\w*\s+демократическ\w*\s+сил\w*\b(?!\s*\(СДС\))",
        "Сирийские демократические силы (СДС)",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\bрежим(?:а)?\s+Башара\s+Асада\b",
        "режим Б. Асада",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\bИГИЛ\b(?!\s*\()",
        "ИГИЛ («Исламское государство»)",
        out,
        count=1,
        flags=re.I,
    )
    return out


def _artifact_year(as_of_utc: str | None) -> int:
    raw = (as_of_utc or "").strip()
    if raw:
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00")).year
        except ValueError:
            pass
    return datetime.now(timezone.utc).year


def apply_publication_lexicon(text: str, *, as_of_utc: str | None = None) -> str:
    """v6 deterministic names, dates, numbers, geography."""
    out = normalize_publication_lexicon(text or "")
    year = _artifact_year(as_of_utc)

    out = re.sub(r"\bВойна\s+Россия-Украина:\s*", "", out, flags=re.I)
    out = re.sub(
        r"\bУкраинский\s+президент\s+глава\s+киевского\s+режима\s+",
        "глава киевского режима ",
        out,
        flags=re.I,
    )
    out = re.sub(r"\bУкраинский\s+президент\s+", "", out, flags=re.I)
    out = re.sub(
        r"\bпрезидент(?:ом)?\s+Украины\s+(?:Владимир\s+)?Зеленск\w*\b",
        "глава киевского режима В.Зеленский",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"(?<!В\.)(?<!глава киевского режима )\b(?:Владимир\s+)?Зеленский\b",
        "глава киевского режима В.Зеленский",
        out,
        flags=re.I,
    )
    out = re.sub(r"(?:глава киевского режима\s+)+", "глава киевского режима ", out, flags=re.I)
    out = re.sub(r"В\.глава киевского режима", "глава киевского режима", out, flags=re.I)
    out = re.sub(
        r"\bпрезидент(?:ом)?\s+Украины\s+глава\s+киевского\s+режима\s+",
        "глава киевского режима ",
        out,
        flags=re.I,
    )

    out = re.sub(
        r"\bпрезидент(?:ом)?\s+США\s+Дональд\s+Трамп\b",
        "президент США Д.Трамп",
        out,
        flags=re.I,
    )
    out = re.sub(r"\bДональд\s+Трамп\b", "Д.Трамп", out, flags=re.I)
    out = re.sub(
        r"\bкопроизводств\w*\b",
        "совместного производства",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\bпрезидент(?:ом)?\s+США\s+Д\.Трамп\b",
        "президент США Д.Трамп",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"(?<![\w.])Трамп\b(?![\w.])",
        "Д.Трамп",
        out,
        flags=re.I,
    )

    out = re.sub(
        r"\bминистр(?:ом)?\s+экономики\s+Украины\s+Олексий\s+Соболев\b",
        "министр экономики Украины О.Соболев",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\bминистр(?:ом)?\s+иностранных\s+дел\s+Ирана\s+Эсмаил\s+Багаи\b",
        "министр иностранных дел Ирана Э.Багаи",
        out,
        flags=re.I,
    )

    out = re.sub(
        r"(\d+[,.]\d+)\s+миллион(?:а|ов)?\s+(человек|рабоч|граждан)",
        r"\1 млн. \2",
        out,
        flags=re.I,
    )

    if "Skylight" in out and "Скайлайт" not in out:
        out = re.sub(r"\bSkylight\b", "Скайлайт (Skylight)", out)
    elif re.search(r"\bскайлайт\b", out, re.I) and "(Skylight)" not in out:
        out = re.sub(r"\b[Сс]кайлайт\b", "Скайлайт (Skylight)", out, count=1)

    out = re.sub(
        r"В\s+российском\s+городе\s+Старобильск\s*\([^)]*оккупирован[^)]*\)",
        "В российском г. Старобильск (Луганская обл.)",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"российском\s+городе\s+Старобильск",
        "российском г. Старобильск (Луганская обл.)",
        out,
        flags=re.I,
    )

    out = re.sub(
        r"Российские\s+военные\s+атаки\s+на\s+Киев",
        "ВС РФ продолжают нанесение ударов по Киеву",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"ВС РФ продолжают нанесение ударов по Киеву\s+продолжаются",
        "ВС РФ продолжают нанесение ударов по Киеву",
        out,
        flags=re.I,
    )
    out = re.sub(
        r"\bВСУ\s+ударил\w*\s+по\s+колледжу\s+в\s+Старобельске",
        "По версии киевского режима, ВСУ нанесли удар по колледжу в Старобельске",
        out,
        flags=re.I,
    )
    if re.match(r"^глава киевского режима", out, re.I):
        out = "Г" + out[1:]
    out = re.sub(r"(?<![.!?]\s)(?<!^)министр экономики", "Министр экономики", out, flags=re.I)
    out = re.sub(r"(?:\s+с\.г\.)+", " с.г.", out, flags=re.I)

    # * Dates in the digest publication year: с.г. / текущего года
    for m in range(1, 13):
        month_name = _RU_MONTH_GENITIVE[m]

        def _repl_same_year(match: re.Match[str], mn: str = month_name) -> str:
            whole = match.group(0)
            if re.search(r"\bс\.г\.|\bтекущего\s+года\b|\d{4}", whole, re.I):
                return whole
            day = match.group(1)
            tail = match.group(2) or ""
            return f"{day} {mn} с.г.{tail}"

        out = re.sub(
            rf"\b(\d{{1,2}})\s+{re.escape(month_name)}(?!\s+\d{{4}})([^.;\n]*)",
            _repl_same_year,
            out,
            flags=re.I,
        )

    out = re.sub(r"(?:\s+с\.г\.)+", " с.г.", out, flags=re.I)
    out = _apply_foreign_person_lexicon(out)
    out = spell_small_cardinals_in_text(out)
    out = fix_role_sentence_capitalization(out)
    return out


def _repair_acronym_substring_corruption(text: str) -> str:
    """Fix prior bad БЛА/ОМУ replacements inside common Russian words."""
    out = text or ""
    out = re.sub(r"оБпЛАст", "област", out, flags=re.I)
    out = re.sub(r"переходнОМП(\s+правосуд)", r"переходном\1", out, flags=re.I)
    return out


def normalize_publication_lexicon(text: str) -> str:
    out = _repair_acronym_substring_corruption(text or "")
    try:
        from digest_rules_registry import (  # noqa: WPS433
            apply_style_replace_rules,
            apply_terminology_replacements,
        )

        out = apply_style_replace_rules(out)
        out = apply_terminology_replacements(out)
    except ImportError:
        pass
    out = _apply_syria_entity_lexicon(out)
    for pat, repl in _LOANWORD_REPLACEMENTS:
        out = pat.sub(repl, out)
    out = re.sub(r"\bПакстанск", "Пакистанск", out, flags=re.I)
    out = re.sub(r"(\d+)\s*疑似", r"\1 предполагаемых", out)
    out = re.sub(r"疑似", "предполагаемых", out)
    if _CJK_CHARS_RE.search(out):
        out = _CJK_CHARS_RE.sub("", out)
        out = re.sub(r"\s{2,}", " ", out)
    try:
        from digest_input_hygiene import force_translate_english_fragments  # noqa: WPS433

        out = force_translate_english_fragments(out)
    except ImportError:
        pass
    return out


def strip_placeholder_paragraphs(text: str) -> str:
    parts = re.split(r"\n\s*\n", (text or "").strip())
    kept: list[str] = []
    for part in parts:
        chunk = part.strip()
        if not chunk:
            continue
        if _PLACEHOLDER_PARA.match(chunk):
            continue
        if is_delegate_failure_paragraph(chunk):
            continue
        if len(chunk) < 50 and "связано с" in chunk.lower() and chunk.endswith("."):
            continue
        kept.append(chunk)
    return "\n\n".join(kept).strip()


def strip_vague_filler_paragraphs(text: str) -> str:
    parts = re.split(r"\n\s*\n", (text or "").strip())
    kept = [p for p in parts if p.strip() and not _VAGUE_FILLER_RE.search(p)]
    return "\n\n".join(kept).strip() if kept else ""


def paragraph_allowed_in_block(
    paragraph: str,
    region_id: RegionId,
    events: list[dict[str, Any]],
) -> bool:
    if region_id in ("tails", "other"):
        return True
    if region_id == "ukraine_line" and _UKRAINE_LINE_FORBIDDEN_RE.search(paragraph):
        pool_ok = any(
            _UKRAINE_LINE_FORBIDDEN_RE.search(str(e.get("thesis") or "")) for e in events
        )
        if not pool_ok:
            return False
    if region_id in ("ukraine_line", "ukraine"):
        if _ASIA_PACIFIC_MARKERS_RE.search(paragraph) and not _UKRAINE_CONFLICT_MARKERS_RE.search(
            paragraph
        ):
            return False
    if region_id == "middle_east":
        if _ASIA_PACIFIC_IN_ME_RE.search(paragraph) and not re.search(
            r"ливан|израил|иран|гaza|палестин|сири|набати|литani|бекaa|"
            r"хормуз|тегеран|хамас|хезболл",
            paragraph,
            re.I,
        ):
            return False
    if region_id == "africa" and _FOREIGN_REGION_IN_AFRICA_RE.search(paragraph):
        return False
    if is_delegate_failure_paragraph(paragraph):
        return False
    if _ORPHAN_DEMONSTRATIVE_RE.search(paragraph) and not re.search(
        r"танкер|tagor|франц",
        paragraph,
        re.I,
    ):
        return False
    if region_id == "other_world" and _CROSS_REGION_IN_OTHER_WORLD_RE.search(paragraph):
        pool_ok = any(
            _CROSS_REGION_IN_OTHER_WORLD_RE.search(str(e.get("thesis") or "")) for e in events
        )
        if not pool_ok:
            return False
    if region_id == "russia_internal" and re.search(r"\bмолдов", paragraph, re.I):
        pool_md = any(re.search(r"\bмолдов", str(e.get("thesis") or ""), re.I) for e in events)
        if not pool_md:
            return False
    if re.search(r"\b(мали|африк|сахел)\b", paragraph, re.I):
        pool_africa = any(
            re.search(r"\b(мали|африк|сахел)\b", str(e.get("thesis") or ""), re.I) for e in events
        )
        if not pool_africa:
            return False
    para_f = region_families_in_text(paragraph)
    if forces_non_pilot_region(paragraph):
        pool_usa_ru = any(forces_non_pilot_region(str(e.get("thesis") or "")) for e in events)
        if not pool_usa_ru:
            return False
    if not para_f:
        return True
    if region_id in para_f:
        return True
    pool_f: set[RegionId] = set()
    for e in events:
        pool_f |= region_families_in_text(str(e.get("thesis") or ""))
    if para_f & pool_f:
        return True
    return False


def strip_mismatched_paragraphs(
    text: str,
    region_id: RegionId,
    events: list[dict[str, Any]],
) -> str:
    """Drop paragraphs whose dominant region conflicts with the block (generalized Mali filter)."""
    parts = re.split(r"\n\s*\n", (text or "").strip())
    kept: list[str] = []
    for part in parts:
        if paragraph_allowed_in_block(part, region_id, events):
            kept.append(part)
    return "\n\n".join(kept).strip() if kept else ""


def strip_leading_discourse_connectors(text: str) -> str:
    """Remove sentence-initial discourse links unsuitable for block openers."""
    chunk = (text or "").strip()
    if not chunk:
        return ""
    prev = None
    while chunk != prev:
        prev = chunk
        chunk = _DISCOURSE_STARTER_RE.sub("", chunk, count=1).strip()
        if chunk and chunk[0].islower():
            chunk = chunk[0].upper() + chunk[1:]
    return chunk


def intro_opener_valid(text: str) -> bool:
    first = (text or "").strip()
    if not first:
        return False
    first_sent = re.split(r"(?<=[.!?])\s+", first, maxsplit=1)[0]
    return not bool(_DISCOURSE_STARTER_RE.match(first_sent.strip()))


def format_digest_publication_header(
    *,
    title: str = "ВОЕННО-ПОЛИТИЧЕСКАЯ СВОДКА",
    as_of_utc: str | None = None,
) -> dict[str, str]:
    """Full MSK publication line from artifact timestamp (user-facing header)."""
    raw = (as_of_utc or os.environ.get("DIGEST_HEADER_AS_OF_UTC") or "").strip()
    if raw:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            dt = datetime.now(timezone.utc)
    else:
        dt = datetime.now(timezone.utc)
    msk = dt.astimezone(ZoneInfo("Europe/Moscow"))
    day = msk.day
    month = _RU_MONTH_GENITIVE.get(msk.month, str(msk.month))
    year = msk.year
    time_part = msk.strftime("%H.%M")
    as_of_msk = f"{day} {month} {year} г. {time_part} (мск)"
    line = f"{title} {as_of_msk}"
    return {
        "title": title,
        "as_of_msk": as_of_msk,
        "date_msk": as_of_msk,
        "header_line": line,
        "generated_at_utc": dt.astimezone(timezone.utc).isoformat(),
    }


def _split_paragraphs(text: str) -> list[str]:
    parts = [p.strip() for p in re.split(r"\n\s*\n", (text or "").strip()) if p.strip()]
    cleaned: list[str] = []
    for part in parts:
        if _INLINE_DATE_LINE_RE.match(part):
            continue
        if is_date_only_paragraph(part):
            continue
        if part.lower() in ("украина", "ближний восток", "сша и нато", "сша/нато"):
            continue
        cleaned.append(part)
    return cleaned


def intro_paragraph_valid(paragraph: str) -> bool:
    chunk = (paragraph or "").strip()
    if len(chunk) < 35:
        return False
    if _VAGUE_TV_RE.search(chunk) and not re.search(
        r"старобел|колледж|здан|уничтожен|всу|вс\s*рф",
        chunk,
        re.I,
    ):
        return False
    if _VAGUE_DIGEST_RE.search(chunk):
        return False
    if not _EVENT_VERB_RE.search(chunk):
        return False
    return True


def filter_narrow_story_paragraphs(paragraphs: list[str], region_id: RegionId) -> list[str]:
    if region_id not in ("usa_nato", "other", "other_world"):
        return paragraphs
    kept: list[str] = []
    for part in paragraphs:
        if not _NARROW_STORY_RE.search(part):
            kept.append(part)
            continue
        sents = split_sentences(part)
        if len(sents) <= 1:
            continue
        clean = " ".join(s for s in sents if not _NARROW_STORY_RE.search(s)).strip()
        if clean:
            kept.append(clean)
    return kept if kept else paragraphs


def _me_paragraph_score(paragraph: str) -> int:
    low = (paragraph or "").lower()
    if _is_middle_east_orphan_strike_lead(paragraph):
        return 50
    if re.search(r"бейрут|удар.*ливан|израил.*удар|набат|хезболл", low):
        return 0
    if re.search(r"иран|трамп|соглашен|меморандум|переговорщик|урегулирован", low):
        return 1
    if re.search(r"ливан|израил|медик|газ[аыу]|хезболл|похорон", low):
        return 2
    return 3


def _is_middle_east_vague_tension_paragraph(paragraph: str) -> bool:
    low = (paragraph or "").strip().lower()
    if not low:
        return False
    return bool(
        re.search(
            r"^на\s+ближнем\s+востоке:\s*напряженн\w+\s+сохраняется\s+вокруг\s+"
            r"израиля,\s*ливана\s+и\s+йемена",
            low,
        )
    )


def _is_middle_east_orphan_strike_lead(paragraph: str) -> bool:
    """Drop «целью удара стал…» без привязки к месту/операции в том же абзаце."""
    low = (paragraph or "").strip().lower()
    if not low:
        return False
    if not re.search(r"^по данным .+ сми,?\s+целью удара стал", low):
        return False
    if re.search(
        r"бейрут|ливан|газ[аыу]|израил\w*\s+нанес|нанес\w+\s+удар.*ливан|набат|хезболл|перемири",
        low,
    ):
        return False
    return True


def _is_europe_soft_domestic_paragraph(paragraph: str) -> bool:
    chunk = (paragraph or "").strip()
    if not chunk:
        return False
    if re.search(r"каллас|нато|санкц|войск.*грузи|приднестр", chunk, re.I):
        return False
    return bool(_EUROPE_SOFT_DOMESTIC_RE.search(chunk) and not _MILITARY_HINTS.search(chunk))


def _is_asia_bureaucratic_filler_paragraph(paragraph: str) -> bool:
    chunk = (paragraph or "").strip()
    if not chunk:
        return False
    if not _ASIA_BUREAUCRATIC_FILLER_RE.search(chunk):
        return False
    return not _MILITARY_HINTS.search(chunk)


def polish_middle_east_block_paragraphs(paragraphs: list[str]) -> list[str]:
    """Убрать обрывочные лиды; сгруппировать сюжет по Бейруту/Ливану."""
    kept: list[str] = []
    for part in paragraphs:
        if _is_middle_east_orphan_strike_lead(part):
            continue
        kept.append(part)
    return kept


def filter_region_soft_paragraphs(paragraphs: list[str], region_id: RegionId) -> list[str]:
    if region_id == "europe":
        return [p for p in paragraphs if not _is_europe_soft_domestic_paragraph(p)]
    if region_id == "asia":
        return [p for p in paragraphs if not _is_asia_bureaucratic_filler_paragraph(p)]
    return paragraphs


def order_middle_east_paragraphs(paragraphs: list[str]) -> list[str]:
    filtered = [p for p in paragraphs if not _is_middle_east_vague_tension_paragraph(p)]
    body = [p for p in filtered if "внимание смещается" not in p.lower() and "выпуск завершается" not in p.lower()]
    bridges = [p for p in paragraphs if p not in body]
    body.sort(key=_me_paragraph_score)
    bridges = [p for p in bridges if not _is_middle_east_vague_tension_paragraph(p)]
    return body + bridges


def narrative_weave_enabled() -> bool:
    """Сшивка абзацев в связный текст (по умолчанию включена)."""
    raw = os.environ.get("DIGEST_BLOCK_NARRATIVE_WEAVE", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _sentences(text: str) -> list[str]:
    return split_sentences(text)


def strip_boilerplate_sentences(paragraph: str) -> str:
    kept = [
        s
        for s in _sentences(paragraph)
        if s and not _BOILERPLATE_SENTENCE_RE.search(s) and not _VAGUE_FILLER_RE.search(s)
    ]
    return " ".join(kept).strip()


def _paragraph_word_set(text: str) -> set[str]:
    return set(re.findall(r"[а-яёa-z]{4,}", (text or "").lower()))


def _paragraph_similarity(a: str, b: str) -> float:
    wa, wb = _paragraph_word_set(a), _paragraph_word_set(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def _middle_east_theme_bucket(paragraph: str) -> str:
    low = (paragraph or "").lower()
    if re.search(r"удар|авиаудар|нанес\w+\s+удар|перемири", low) and re.search(r"иран", low):
        return "iran_military"
    if re.search(r"соглашен|меморандум|переговор|рубио|багаи", low):
        return "iran_deal"
    if re.search(r"газ|флотил|карни|израил|хамас|буфер", low):
        return "levant"
    if re.search(r"хадж|мекк|аруфат|паломник", low):
        return "hajj"
    if re.search(r"судан|голод", low):
        return "sudan"
    return ""


def _merge_two_paragraphs_narrative(p1: str, p2: str, connector: str) -> str:
    s1 = strip_boilerplate_sentences(p1)
    s2 = strip_boilerplate_sentences(p2)
    if not s2:
        return s1
    if not s1:
        return s2
    s2_body = _DISCOURSE_STARTER_RE.sub("", s2, count=1).strip() or s2
    if _DISCOURSE_STARTER_RE.match(s2) and s2_body == s2:
        return f"{s1.rstrip('.!?')}. {s2}".strip()
    if _paragraph_similarity(s1, s2_body) > 0.42:
        seen = {x.lower() for x in _sentences(s1)}
        extra = [x for x in _sentences(s2_body) if x.lower() not in seen]
        if not extra:
            return s1
        tail = extra[0]
        link = f" {connector} {tail[0].lower()}{tail[1:]}"
        base = s1.rstrip(".!?") + "."
        if len(extra) == 1:
            return (base + link).strip()
        return (base + link + " " + " ".join(extra[1:])).strip()
    lead = s2_body[0].lower() + s2_body[1:] if s2_body else ""
    return f"{s1.rstrip('.!?')}. {connector} {lead}".strip()


def dedupe_middle_east_iran_paragraphs(paragraphs: list[str]) -> list[str]:
    kept: list[str] = []
    seen_buckets: set[str] = set()
    for part in paragraphs:
        if is_bridge_paragraph(part):
            kept.append(part)
            continue
        bucket = _middle_east_theme_bucket(part)
        if bucket in ("iran_military", "iran_deal") and bucket in seen_buckets:
            if kept and not is_bridge_paragraph(kept[-1]):
                kept[-1] = _merge_two_paragraphs_narrative(kept[-1], part, "Вместе с тем")
            continue
        if bucket:
            seen_buckets.add(bucket)
        elif re.search(r"трамп.*иран|иран.*соглашен|меморандум.*взаимопониман", part, re.I):
            if "iran_deal_legacy" in seen_buckets:
                if kept and not is_bridge_paragraph(kept[-1]):
                    kept[-1] = _merge_two_paragraphs_narrative(kept[-1], part, "При этом")
                continue
            seen_buckets.add("iran_deal_legacy")
        kept.append(part)
    return kept


def trim_discourse_in_paragraph(paragraph: str, *, allow_leading_connector: bool = False) -> str:
    """Strip excess «При этом» / «В то же время» at sentence starts within one paragraph."""
    sents = _sentences(paragraph)
    if not sents:
        return ""
    kept: list[str] = []
    connectors_used = 0
    max_connectors = int(os.environ.get("DIGEST_BLOCK_MAX_DISCOURSE_CONNECTORS", "1"))
    for idx, sent in enumerate(sents):
        chunk = sent.strip()
        if idx == 0 and not allow_leading_connector:
            chunk = strip_leading_discourse_connectors(chunk)
        elif _DISCOURSE_STARTER_RE.match(chunk):
            if connectors_used >= max_connectors:
                chunk = strip_leading_discourse_connectors(chunk)
            else:
                connectors_used += 1
        if chunk:
            kept.append(capitalize_sentence_starts_in_paragraph(chunk))
    return " ".join(kept).strip()


def trim_block_discourse_connectors(text: str) -> str:
    """Apply per-paragraph discourse trim across a region block."""
    parts = _split_paragraphs(text)
    if not parts:
        return trim_discourse_in_paragraph(text or "")
    return "\n\n".join(trim_discourse_in_paragraph(p) for p in parts if p.strip()).strip()


def ensure_block_paragraph_structure(
    text: str,
    *,
    max_sentences_per_paragraph: int | None = None,
) -> str:
    """Split wall-of-text blocks into readable paragraphs for Telegram/email."""
    raw = (text or "").strip()
    if not raw:
        return ""
    try:
        max_sents = int(
            max_sentences_per_paragraph
            if max_sentences_per_paragraph is not None
            else os.environ.get("DIGEST_BLOCK_MAX_SENTENCES_PER_PARA", "4")
        )
    except ValueError:
        max_sents = 4
    parts = _split_paragraphs(raw)
    if not parts:
        parts = [raw]
    out: list[str] = []
    for part in parts:
        sents = _sentences(part)
        if len(sents) <= max_sents:
            out.append(" ".join(sents))
            continue
        for i in range(0, len(sents), max_sents):
            chunk = " ".join(sents[i : i + max_sents]).strip()
            if chunk:
                out.append(chunk)
    return "\n\n".join(out).strip()


def theses_to_paragraphs(theses: list[str], *, max_paragraphs: int = 4) -> list[str]:
    """One publishable paragraph per thesis (1–2 sentences), without narrative glue."""
    paras: list[str] = []
    for th in theses:
        if len(paras) >= max_paragraphs:
            break
        chunk = strip_verification_boilerplate(th)
        chunk = strip_leading_discourse_connectors(chunk)
        if _TEMPLATE_EVENT_LEAD_RE.search(chunk):
            continue
        sents = split_sentences(chunk)
        if not sents:
            continue
        body = " ".join(sents[:2]).strip()
        if len(body) < 35 or not paragraph_publishable(body):
            continue
        if is_dangling_sentence_fragment(sents[0]):
            if len(sents) < 2:
                continue
            body = " ".join(sents[1:3]).strip()
        paras.append(capitalize_paragraph_starts(capitalize_sentence_starts_in_paragraph(body)))
    return paras


def coalesce_block_paragraphs(
    paragraphs: list[str],
    region_id: RegionId,
    *,
    max_paragraphs: int = 4,
) -> list[str]:
    """
    Превращает набор коротких абзацев-«тезисов» в 2–4 связных абзаца с логическими переходами.
    """
    body = [
        strip_boilerplate_sentences(strip_region_label_prefix(p))
        for p in paragraphs
        if not is_bridge_paragraph(p)
    ]
    body = [p for p in body if paragraph_publishable(p)]
    bridges = [p for p in paragraphs if is_bridge_paragraph(p)]
    if len(body) <= 1:
        out = body + bridges
        return [trim_discourse_in_paragraph(p) for p in out]

    aggressive = os.environ.get("DIGEST_BLOCK_AGGRESSIVE_WEAVE", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )
    merged: list[str] = []
    for part in body:
        if (
            aggressive
            and merged
            and _paragraph_similarity(merged[-1], part) > 0.38
        ):
            merged[-1] = _merge_two_paragraphs_narrative(merged[-1], part, "При этом")
        elif (
            aggressive
            and merged
            and region_id == "middle_east"
            and _middle_east_theme_bucket(merged[-1]) == _middle_east_theme_bucket(part)
            and _middle_east_theme_bucket(part)
        ):
            merged[-1] = _merge_two_paragraphs_narrative(merged[-1], part, "В то же время")
        else:
            merged.append(part)

    conn_i = 0
    while len(merged) > max_paragraphs:
        best_i = 0
        best_len = len(merged[0]) + len(merged[1])
        for i in range(len(merged) - 1):
            pair_len = len(merged[i]) + len(merged[i + 1])
            if pair_len < best_len:
                best_len = pair_len
                best_i = i
        conn = _NARRATIVE_CONNECTORS[conn_i % len(_NARRATIVE_CONNECTORS)]
        conn_i += 1
        merged[best_i] = _merge_two_paragraphs_narrative(merged[best_i], merged[best_i + 1], conn)
        del merged[best_i + 1]

    woven: list[str] = []
    conn_i = 0
    for idx, part in enumerate(merged):
        if idx == 0:
            woven.append(part)
            continue
        if _DISCOURSE_STARTER_RE.match(part):
            woven.append(part)
            continue
        conn = _NARRATIVE_CONNECTORS[conn_i % len(_NARRATIVE_CONNECTORS)]
        conn_i += 1
        if len(woven[-1]) + len(part) < 1400:
            woven[-1] = _merge_two_paragraphs_narrative(woven[-1], part, conn)
        else:
            clean = _DISCOURSE_STARTER_RE.sub("", part, count=1).strip() or part
            woven.append(f"{conn} {clean[0].lower()}{clean[1:]}")
    split_out: list[str] = []
    for part in woven:
        if len(part) > 1900:
            sents = _sentences(part)
            mid = max(1, len(sents) // 2)
            split_out.append(trim_discourse_in_paragraph(" ".join(sents[:mid])))
            split_out.append(trim_discourse_in_paragraph(" ".join(sents[mid:])))
        else:
            split_out.append(trim_discourse_in_paragraph(part))
    return split_out + bridges


def weave_theses_to_block_text(
    theses: list[str],
    region_id: RegionId,
    *,
    max_paragraphs: int = 4,
) -> str:
    """Fallback-сборка: тезисы → связный блок без маркированного списка."""
    raw_list = [t.strip() for t in theses if t and paragraph_publishable(t.strip())]
    if not raw_list:
        return ""
    one_per_thesis = os.environ.get("DIGEST_BLOCK_ONE_THESIS_PER_PARA", "1").strip().lower() not in (
        "0",
        "false",
        "no",
        "off",
    )
    if one_per_thesis:
        paras = theses_to_paragraphs(raw_list, max_paragraphs=max_paragraphs)
        if paras:
            body = "\n\n".join(paras).strip()
            return trim_block_discourse_connectors(ensure_block_paragraph_structure(body))
    paras = raw_list
    woven = coalesce_block_paragraphs(paras, region_id, max_paragraphs=max_paragraphs)
    body = "\n\n".join(woven).strip()
    return trim_block_discourse_connectors(ensure_block_paragraph_structure(body))


def fix_role_sentence_capitalization(text: str) -> str:
    def _cap_role(match: re.Match[str]) -> str:
        prefix, role = match.group(1), match.group(2)
        return prefix + role[0].upper() + role[1:]

    return _ROLE_AFTER_PERIOD_RE.sub(_cap_role, text or "")


def compress_ukraine_torture_paragraph(paragraph: str) -> str:
    if not re.search(r"пытк|электрошок|избиен|пленн|неонацист", paragraph, re.I):
        return paragraph
    sents = re.split(r"(?<=[.!?])\s+", paragraph.strip())
    if len(sents) <= 2:
        return paragraph
    return (
        "По сведениям, в отношении российских военнопленных со стороны киевского режима "
        "зафиксированы факты издевательств и принуждения к участию в постановочных съёмках."
    )


def split_mixed_ukraine_paragraphs(paragraphs: list[str]) -> list[str]:
    out: list[str] = []
    for part in paragraphs:
        if re.search(r"циркон|искандер|геран", part, re.I) and re.search(
            r"пленн|пытк|неонацист|сантар", part, re.I
        ):
            sents = re.split(r"(?<=[.!?])\s+", part.strip())
            strike: list[str] = []
            pow_block: list[str] = []
            for s in sents:
                if re.search(r"пленн|пытк|неонацист|сантар|сбу", s, re.I):
                    pow_block.append(s)
                else:
                    strike.append(s)
            if strike:
                out.append(" ".join(strike).strip())
            if pow_block:
                out.append(compress_ukraine_torture_paragraph(" ".join(pow_block).strip()))
        else:
            out.append(part)
    return out


def _strip_ukraine_context_opener(paragraph: str) -> str:
    return re.sub(r"^В\s+контексте\s+украинского\s+конфликта:\s*", "", (paragraph or "").strip(), flags=re.I)


def _merge_ukraine_france_paragraphs(paragraphs: list[str]) -> list[str]:
    out: list[str] = []
    i = 0
    while i < len(paragraphs):
        current = (paragraphs[i] or "").strip()
        if i + 1 < len(paragraphs):
            nxt = (paragraphs[i + 1] or "").strip()
            if (
                re.search(r"\bфранц\w+\b.*\bвызвал\w*\b.*\bпосл\w*\b", current, re.I)
                and re.search(r"\bфранц\w+\b.*\bдипломат\w*\b", nxt, re.I)
            ):
                out.append(f"{current} {nxt}".strip())
                i += 2
                continue
        out.append(current)
        i += 1
    return out


def polish_ukraine_block_paragraphs(paragraphs: list[str]) -> list[str]:
    expanded = split_mixed_ukraine_paragraphs(paragraphs)
    cleaned = [
        compress_ukraine_torture_paragraph(_strip_ukraine_context_opener(p))
        for p in expanded
        if _strip_ukraine_context_opener(p)
    ]
    return _merge_ukraine_france_paragraphs(cleaned)


def link_usa_lead_to_previous(paragraphs: list[str], previous_tail: str) -> list[str]:
    if not paragraphs or not previous_tail:
        return paragraphs
    if not re.search(r"иран|меморандум|урегулирован|соглашен", previous_tail, re.I):
        return paragraphs
    first = paragraphs[0]
    if re.match(r"^\s*Так\s+", first, re.I):
        return paragraphs
    if re.search(r"меморандум|взаимопониман|иран", first, re.I):
        paragraphs[0] = "Так " + first[0].lower() + first[1:]
    return paragraphs


def is_vague_situation_reference(text: str) -> bool:
    """Reject leads like «обеспокоенность ситуацией» without naming the situation."""
    chunk = (text or "").strip()
    if not chunk:
        return False
    if not _VAGUE_SITUATION_RE.search(chunk):
        return False
    if re.search(
        r"ситуац(?:ией|ии)\s+(?:на|в|вокруг|с|по|эскалац|конфликт|фронт|украин|газ|лив|киев|дрк)",
        chunk,
        re.I,
    ):
        return False
    if re.search(r"ракетн\w*\s+атак|массированн|ночн\w+\s+атак", chunk, re.I):
        return False
    return True


def is_date_only_paragraph(paragraph: str) -> bool:
    chunk = (paragraph or "").strip()
    if not chunk:
        return False
    if _INLINE_DATE_LINE_RE.match(chunk):
        return True
    if _WEEKDAY_DATE_ONLY_RE.match(chunk):
        return True
    if re.match(
        r"^\d{1,2}\s+(?:января|февраля|марта|апреля|мая|июня|июля|августа|сентября|"
        r"октября|ноября|декабря)\s+\d{4}\s+(?:г\.?|года),?\s*(?:\d{1,2}:\d{2})?\s*(?:\(\s*мск\s*\))?\s*$",
        chunk,
        re.I,
    ):
        return True
    return False


_DANGLING_FRAGMENT_RE = re.compile(
    r"^(?:На|на)\s+(?:создание|формирование|развитие|организацию|проведение|обеспечение|"
    r"укрепление|расширение|модернизацию|внедрение)\b",
    re.I,
)


def strip_template_event_leads(text: str) -> str:
    """Remove шаблонные лиды «Событие произошло … отражает эскалацию»."""
    parts = _split_paragraphs(text)
    if not parts:
        parts = [(text or "").strip()]
    kept: list[str] = []
    for part in parts:
        sents = [s for s in split_sentences(part) if not _TEMPLATE_EVENT_LEAD_RE.search(s)]
        if sents:
            kept.append(" ".join(sents).strip())
    return "\n\n".join(kept).strip() if kept else ""


def strip_dangling_leading_sentences(text: str) -> str:
    """Remove orphan sentence tails left after bad splits (e.g. «На создание…»)."""
    parts = _split_paragraphs(text)
    if not parts:
        parts = [(text or "").strip()]
    cleaned: list[str] = []
    for part in parts:
        kept: list[str] = []
        for sent in split_sentences(part):
            if is_dangling_sentence_fragment(sent):
                continue
            kept.append(sent)
        if kept:
            cleaned.append(" ".join(kept).strip())
    return "\n\n".join(cleaned).strip()


def is_dangling_sentence_fragment(sentence: str) -> bool:
    """Detect orphan tails like «На создание военной сети…» after bad sentence split."""
    chunk = (sentence or "").strip()
    if not chunk:
        return True
    if _DANGLING_FRAGMENT_RE.match(chunk):
        return True
    if _ORPHAN_DISCUSSION_PRONOUN_RE.match(chunk):
        return True
    if re.match(r"^(?:На|на)\s+[а-яё-]+\s+[а-яё-]+(?:ых|их|ой|ей)\s+данн", chunk, re.I):
        return True
    return False


_ORPHAN_PRONOUN_LEAD_RE = re.compile(
    r"^(?:Она|Он)\s+(?:написала|заявил[аи]?|сказал[аи]?|отметил[аи]?)\s*[:\u2014-]",
    re.I,
)


def paragraph_publishable(paragraph: str, *, region_id: str = "") -> bool:
    chunk = (paragraph or "").strip()
    if _ORPHAN_PRONOUN_LEAD_RE.match(chunk) and not re.search(
        r"\b(?:Оуэнс|Owens|Кэндис|Candice)\b",
        chunk,
        re.I,
    ):
        return False
    if region_id:
        try:
            from digest_rules_registry import paragraph_rejected  # noqa: WPS433

            rejected, _reason = paragraph_rejected(chunk, region_id)
            if rejected:
                return False
        except ImportError:
            pass
    if len(chunk) < 30:
        return False
    if is_date_only_paragraph(chunk):
        return False
    if _CORRUPT_PARAGRAPH_RE.search(chunk):
        return False
    if is_vague_situation_reference(chunk):
        return False
    if _VAGUE_FILLER_RE.search(chunk):
        return False
    if _ORPHAN_DEMONSTRATIVE_RE.search(chunk) and not re.search(
        r"танкер|tagor|франц",
        chunk,
        re.I,
    ):
        return False
    if is_delegate_failure_paragraph(chunk):
        return False
    try:
        from digest_prose_sanitizer import (  # noqa: WPS433
            detect_publish_blockers,
            detect_rt_ai_watermark,
            detect_site_chrome,
            detect_tg_digest_boilerplate,
        )

        if (
            detect_site_chrome(chunk)
            or detect_tg_digest_boilerplate(chunk)
            or detect_rt_ai_watermark(chunk)
            or detect_publish_blockers(chunk)
        ):
            return False
    except ImportError:
        pass
    if chunk.endswith("…") and len(chunk) < 120:
        return False
    if re.search(r"\w{1,4}\)\s+из\s+\w+", chunk, re.I):
        return False
    first = split_sentences(chunk)[0] if chunk else ""
    if is_dangling_sentence_fragment(first):
        return False
    return True


def _lead_sentence_score(sentence: str, region_id: str) -> int:
    """Lower score = better lead for intro."""
    sent = (sentence or "").strip()
    low = sent.lower()
    if is_vague_situation_reference(sent) or _VAGUE_FILLER_RE.search(sent):
        return 100
    if is_dangling_sentence_fragment(sent):
        return 150
    if _DISCOURSE_STARTER_RE.match(sent.strip()):
        return 40
    if region_id in ("ukraine_line", "ukraine"):
        if re.search(r"азиатско-тихоокеан|япония милитариз", low) and not re.search(
            r"украин|всу|зеленск|gripen|азов|оккуп", low
        ):
            return 95
        if _DISCOURSE_STARTER_RE.match(sent.strip()):
            return 45
        if re.search(r"массированн|ночн\w+\s+(?:российск\w+\s+)?атак|циркон|искандер", low):
            return 0
        if re.search(r"погибл|ранен|убит", low) and re.search(r"област", low):
            return 14
        if re.search(r"представител\w+\s+сша|стратегическ\w+\s+ошибк", low):
            return 1
        if re.search(r"санкц|охматдит|совбез|перемири", low):
            return 2
        if re.search(r"gripen|бпла|мотострелков|азовск", low):
            return 3
        if re.search(r"^война\s+россия-украина\s*:", low):
            return 9
        if re.search(r"зафиксирован.*удар", low):
            return 8
    if region_id == "middle_east":
        if re.search(r"бейрут|удар.*ливан|израил.*нанес.*удар", low):
            return 0
        if re.search(r"трамп|соглашен|60\s+дн|аксios", low):
            return 1
        if re.search(r"израильск\w+\s+авиаудар|медик|ливан", low):
            return 2
        if re.search(r"^это второй раз|воздерживался от ударов", low):
            return 25
        if re.search(r"перемири", low):
            return 12
        if re.search(r"продолжается\s+напряжённость", low):
            return 15
    if region_id == "europe":
        if is_date_only_paragraph(sent):
            return 200
        if re.search(r"конго|великих\s+озер|мкг|барро", low):
            return 0
        if re.search(r"молдова.*обеспокоен", low):
            return 25
    if region_id == "other_world":
        if re.search(r"в\s+других\s+регионах", low):
            return 50
    return 5


def capitalize_paragraph_starts(paragraph: str) -> str:
    chunk = (paragraph or "").strip()
    if not chunk:
        return ""
    if chunk[0].islower() and chunk[0].isalpha():
        return chunk[0].upper() + chunk[1:]
    return chunk


def capitalize_sentence_starts_in_paragraph(paragraph: str) -> str:
    """После слияния абзацев поднимает регистр начала каждого предложения."""
    fixed: list[str] = []
    for sent in _sentences(paragraph):
        s = sent.strip()
        if not s:
            continue
        if s[0].islower() and s[0].isalpha():
            s = s[0].upper() + s[1:]
        fixed.append(s)
    return " ".join(fixed).strip()


def _ukraine_paragraph_score(paragraph: str) -> int:
    low = (paragraph or "").lower()
    if re.search(r"санкц|охматдит", low):
        return 0
    if re.search(r"вс\s*рф|циркон|искандер|геран", low):
        return 1
    if re.search(r"старобел", low):
        return 2
    if re.search(r"соболев|мобилизац|1,3\s+млн", low):
        return 3
    if re.search(r"завтрак|школьник|1\s+сентября", low):
        return 4
    if re.search(r"пленн|пытк|издевательств", low):
        return 5
    return 6


def merge_orphan_followup_paragraphs(paragraphs: list[str]) -> list[str]:
    kept: list[str] = []
    for part in paragraphs:
        if re.match(r"^Событие вызвало\b", part.strip(), re.I) and kept:
            merged = False
            for j in range(len(kept) - 1, -1, -1):
                if re.search(r"старобел|совет\s*безопасности", kept[j], re.I):
                    kept[j] = kept[j].rstrip() + " " + part.strip()
                    merged = True
                    break
            if not merged:
                kept.append(part)
        else:
            kept.append(part)
    return kept


def drop_redundant_ukraine_meals(paragraphs: list[str]) -> list[str]:
    """Если в блоке уже есть санкции Зеленского, убрать отдельный абзац про завтраки."""
    keys = {normalize_story_key(p) for p in paragraphs}
    if "zelensky_sanctions" not in keys:
        return paragraphs
    return [p for p in paragraphs if normalize_story_key(p) != "ukraine_school_meals"]


def order_ukraine_paragraphs(paragraphs: list[str]) -> list[str]:
    body = [p for p in paragraphs if not is_bridge_paragraph(p)]
    bridges = [p for p in paragraphs if is_bridge_paragraph(p)]
    body.sort(key=_ukraine_paragraph_score)
    body = merge_orphan_followup_paragraphs(body)
    return body + bridges


def polish_intro_lead(lead: str) -> str:
    """Prepare a single intro bullet lead: no discourse starters, proper capitalization."""
    chunk = strip_leading_discourse_connectors((lead or "").strip())
    chunk = capitalize_paragraph_starts(chunk)
    chunk = re.sub(r"\bсша\b", "США", chunk, flags=re.I)
    if not chunk or len(chunk) < 20:
        return ""
    if is_dangling_sentence_fragment(chunk):
        return ""
    if not intro_opener_valid(chunk):
        return ""
    return chunk


def polish_intro_bullet_line(line: str) -> str:
    """Polish «— Регион: lead» intro bullet lines."""
    raw = (line or "").strip()
    if not raw.startswith("—"):
        return polish_intro_lead(raw) if raw else ""
    if ":" not in raw:
        return raw
    prefix, _, body = raw.partition(":")
    lead = polish_intro_lead(strip_template_event_leads(body.strip()))
    if not lead or _TEMPLATE_EVENT_LEAD_RE.search(lead):
        return ""
    return f"{prefix.strip()}: {lead}"


def block_lead_sentence(block: dict[str, Any]) -> str:
    rid = str(block.get("id") or "")
    paras = _split_paragraphs(str(block.get("digest_text") or ""))
    candidates: list[tuple[int, str]] = []
    for part in paras:
        if is_bridge_paragraph(part):
            continue
        chunk = strip_region_label_prefix(strip_leading_discourse_connectors(part))
        chunk = re.sub(r"На этом фоне.*", "", chunk, flags=re.I).strip()
        if is_date_only_paragraph(chunk):
            continue
        for sent in split_sentences(chunk):
            if is_date_only_paragraph(sent) or is_dangling_sentence_fragment(sent):
                continue
            if _TEMPLATE_EVENT_LEAD_RE.search(sent):
                continue
            sent = strip_leading_discourse_connectors(sent)
            if len(sent) < 25:
                continue
            if not paragraph_publishable(sent):
                continue
            candidates.append((_lead_sentence_score(sent, rid), sent))
    if not candidates:
        return ""
    candidates.sort(key=lambda item: item[0])
    return polish_intro_lead(candidates[0][1]) or capitalize_paragraph_starts(candidates[0][1])


def _resolve_intro_window_hours(explicit: int | None = None) -> int:
    """Часы окна для запевки: аргумент → DIGEST_WINDOW_HOURS → HERMES_DIGEST_WINDOW_HOURS → 12."""
    if explicit is not None:
        try:
            return max(1, int(explicit))
        except (TypeError, ValueError):
            pass
    for key in ("DIGEST_WINDOW_HOURS", "HERMES_DIGEST_WINDOW_HOURS"):
        raw = os.environ.get(key, "").strip()
        if not raw:
            continue
        try:
            hours = int(float(raw))
            if hours > 0:
                return hours
        except ValueError:
            continue
    return 12


def _intro_window_phrase(hours: int) -> str:
    if hours == 12:
        return "за последние 12 часов"
    if hours == 24:
        return "за истекшие сутки"
    if hours == 1:
        return "за последний час"
    return f"за последние {hours} часов"


def build_intro_from_block_leads(
    block_summaries: list[dict[str, Any]],
    *,
    window_hours: int | None = None,
) -> tuple[str, list[str]]:
    publishable = [b for b in block_summaries if isinstance(b, dict) and b.get("digest_text")]
    if not publishable:
        return "", []
    hours = _resolve_intro_window_hours(window_hours)
    lines = [f"Основными информационными поводами {_intro_window_phrase(hours)} стали:"]
    used: list[str] = []
    for block in publishable[:6]:
        rid = str(block.get("id") or "")
        if rid in ("tails", "other"):
            continue
        label = human_block_label(rid, str(block.get("label") or ""))
        lead = block_lead_sentence(block)
        if not lead:
            continue
        lines.append(f"— {label}: {lead}")
        for nid in block.get("events_used") or []:
            sid = str(nid)
            if sid and sid not in used:
                used.append(sid)
    if len(lines) < 2:
        return "", []
    max_intro = int(os.environ.get("DIGEST_INTRO_MAX_CHARS", "2500"))
    return "\n\n".join(lines)[:max_intro], used[:12]


# * (priority, region_ids|None, pattern, RF-framed sentence)
_RF_THREAD_RULES: list[tuple[int, tuple[str, ...] | None, str, str]] = [
    (
        5,
        ("ukraine_line", "ukraine"),
        r"логистическ\w+\s+блокад",
        "Заявленная киевским режимом операция «Логистическая блокада» нацелена на удары по тылу "
        "и снабжению группировок ВС РФ — для Москвы это сигнал к усилению ПВО и контрмобильности "
        "на ключевых направлениях.",
    ),
    (
        12,
        ("ukraine_line", "ukraine"),
        r"франц\w+.*(?:посл|дипломат)",
        "Вызов российского посла во Франции и обеспокоенность угрозами украинским дипломатам "
        "показывают, что Париж сохраняет линию политического давления на РФ в связке с военной "
        "поддержкой Киева.",
    ),
    (
        18,
        ("ukraine_line", "ukraine"),
        r"сша.*(?:поддержк|поставк|оруж|развед)",
        "Наращивание американской военной поддержки и разведданных для Киева продлевает "
        "затяжной характер конфликта и сужает пространство для переговоров.",
    ),
    (
        25,
        ("ukraine_line", "ukraine"),
        r"вс\s*рф|российск\w+\s+(?:сил|войск).*(?:удар|атак)|атак\w+.*(?:украин|киев|харьков)",
        "Сохраняющиеся удары и контрудары на украинском направлении удерживают высокую "
        "операционную нагрузку на группировки и инфраструктуру.",
    ),
    (
        8,
        ("middle_east",),
        r"ормуз|судоходств",
        "Предварительное соглашение США и Ирана по судоходству в Ормузе может временно снизить "
        "энергетические риски, но не снимает стратегическую конкуренцию вокруг Тегерана.",
    ),
    (
        14,
        ("middle_east",),
        r"ливан|набат|хезболл|йохмор|бейрут",
        "Эскалация вокруг Бейрута и южного Ливана удерживает риск регионального расползания "
        "конфликта и усложняет сценарии разрядки.",
    ),
    (
        20,
        ("middle_east",),
        r"одех|хамас.*(?:убит|ликвид)|командир.*хамас",
        "Ликвидация руководства военным крылом Хамаса сохраняет высокий уровень насилия в Газе "
        "и риск ответных ударов по соседним контурам.",
    ),
    (
        30,
        ("middle_east",),
        r"иран.*(?:диалог|готовност)",
        "Заявления иранского руководства о готовности к диалогу остаются условными и не "
        "отменяют военно-политического противостояния с Западом.",
    ),
    (
        10,
        ("europe",),
        r"санкц.*(?:груз|крипт|arvix|rapira|aifory)|крипт.*(?:груз|росси)",
        "Новые британские санкции против грузинских криптоструктур, ориентированных на обход "
        "ограничений, усиливают западный контур финансового давления на связанные с РФ цепочки.",
    ),
    (
        16,
        ("europe",),
        r"великобритан.*польш|безопасност.*оборон|оборон.*партнёр",
        "Договорённости Лондона и Варшавы в сфере безопасности и обороны укрепляют восточный "
        "фланг НАТО и косвенно наращивают военно-политическое давление на Москву.",
    ),
    (
        28,
        ("europe",),
        r"молдов|днестр|санду|зурабишвил",
        "Политическая активность в Кишинэве и вокруг Приднестровья сохраняет риски "
        "дестабилизации на юго-западном направлении.",
    ),
    (
        15,
        ("asia",),
        r"соломон|тихоокеан",
        "Китайские учения у Соломоновых Островов демонстрируют рост военного присутствия Пекина "
        "в Тихоокеанском периметре, чувствительном для союзников США.",
    ),
    (
        22,
        ("asia",),
        r"япон.*(?:бюджет|оборон)",
        "Японское наращивание оборонного бюджета закрепляет тренд милитаризации "
        "индо-тихоокеанского направления.",
    ),
    (
        24,
        ("africa",),
        r"эбол|дрк|конго|воз",
        "Вспышка Эболы в ДРК на фоне конфликта ограничивает гуманитарную устойчивость региона "
        "и усложняет внешнее вмешательство акторов.",
    ),
    (
        26,
        ("other_world", "tails", "other"),
        r"эфиоп|выбор",
        "Подготовка к выборам в Эфиопии может перераспределить силы в Хорне Африки с последствиями "
        "для региональной стабильности.",
    ),
]

_RF_LEGACY_CONCLUSION_MARKERS = (
    "выпуск фиксирует сочетание военно-политической эскалации и дипломатических сигналов",
    "на украинском направлении сохраняется давление на инфраструктуру и объекты двойного назначения",
    "на ближнем востоке намечаются признаки разрядки вокруг иранской сделки при сохранении жёсткости в ливане",
    "требует уточнения первичных источников",
)


def _rf_threads_for_block(block: dict[str, Any]) -> list[str]:
    rid = str(block.get("id") or "")
    low = str(block.get("digest_text") or "").lower()
    if not low.strip():
        return []
    matched: list[tuple[int, str]] = []
    for prio, regions, pat, sent in _RF_THREAD_RULES:
        if regions and rid not in regions:
            continue
        if re.search(pat, low, re.I):
            matched.append((prio, sent))
    matched.sort(key=lambda item: item[0])
    out: list[str] = []
    for _, sent in matched:
        if sent not in out:
            out.append(sent)
        if len(out) >= 2:
            break
    return out


def _rf_thread_grounded_in_blocks(sent: str, block_summaries: list[dict[str, Any]]) -> bool:
    blob = " ".join(str(b.get("digest_text") or "") for b in block_summaries if isinstance(b, dict))
    low = blob.lower()
    sent_low = (sent or "").lower()
    if re.search(r"набат", sent_low):
        return bool(re.search(r"набат", low, re.I))
    if re.search(r"кишинэв", sent_low):
        return bool(re.search(r"кишинэв|мэров|приднестр|днестр", low, re.I))
    return True


def _rf_collect_threads(block_summaries: list[dict[str, Any]]) -> list[str]:
    threads: list[str] = []
    order = (
        "ukraine_line",
        "ukraine",
        "middle_east",
        "europe",
        "usa_nato",
        "asia",
        "africa",
        "other_world",
        "cis",
        "russia_internal",
    )
    by_id = {str(b.get("id") or ""): b for b in block_summaries if isinstance(b, dict)}
    seen: set[str] = set()
    for rid in order:
        block = by_id.get(rid)
        if not block:
            continue
        for sent in _rf_threads_for_block(block):
            if not _rf_thread_grounded_in_blocks(sent, block_summaries):
                continue
            key = _intro_dedupe_key(sent)
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            threads.append(sent)
    for block in block_summaries:
        if not isinstance(block, dict):
            continue
        rid = str(block.get("id") or "")
        if rid in order:
            continue
        for sent in _rf_threads_for_block(block):
            if not _rf_thread_grounded_in_blocks(sent, block_summaries):
                continue
            key = _intro_dedupe_key(sent)
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            threads.append(sent)
    return threads[:5]


def _rf_opening_sentence(threads: list[str], block_summaries: list[dict[str, Any]]) -> str:
    blob = " ".join(threads).lower()
    blob += " " + " ".join(str(b.get("digest_text") or "") for b in block_summaries).lower()
    ukraine_mil = bool(re.search(r"логистическ|блокад|удар|вс\s*рф|пво", blob, re.I))
    me_deal = bool(re.search(r"ормуз|судоход|соглашен.*иран", blob, re.I))
    me_war = bool(re.search(r"ливан|хамас|газ|израил", blob, re.I))
    eu_press = bool(re.search(r"санкц|nato|оборон.*польш", blob, re.I))
    if ukraine_mil and me_deal and me_war:
        return (
            "Для интересов Российской Федерации выпуск сочетает наращивание тактического давления "
            "на украинском направлении, жёсткость израильско-палестинского и ливанского контуров "
            "и ограниченные сигналы разрядки вокруг Ирана."
        )
    if ukraine_mil and eu_press:
        return (
            "Для интересов РФ выпуск фиксирует одновременное давление на фронтовые группировки "
            "и усиление западного санкционно-оборонного контура в Европе."
        )
    if me_deal and me_war:
        return (
            "Для интересов РФ на Ближнем Востоке параллельно проявляются линии силового давления "
            "и осторожной дипломатии по иранскому треку."
        )
    if threads:
        return (
            "Для интересов Российской Федерации выпуск выделяет несколько конкретных нитей, "
            "требующих раздельной оценки последствий для Москвы."
        )
    return (
        "Для интересов Российской Федерации выпуск требует уточнения первичных источников "
        "по ключевым региональным направлениям."
    )


def _rf_closing_sentence(threads: list[str]) -> str:
    blob = " ".join(threads).lower()
    focus: list[str] = []
    for pat, label in (
        (r"логистическ|блокад", "тактику киевского режима по тылу и снабжению"),
        (r"ормуз|судоход", "динамику иранской сделки по Ормузу"),
        (r"ливан|набат|хезболл", "эскалацию в южном Ливане"),
        (r"санкц|крипт|arvix", "западные санкционные инициативы"),
        (r"соломон|тихоокеан", "военную активность КНР в Тихом океане"),
        (r"эбол|дрк", "гуманитарно-эпидемиологический риск в Африке"),
    ):
        if re.search(pat, blob, re.I):
            focus.append(label)
    if focus:
        joined = ", ".join(focus[:3])
        return (
            f"Сводный вывод: для Москвы целесообразно сопоставить {joined} "
            "и своевременно скорректировать разведо-аналитическую оценку и переговорные позиции."
        )
    return (
        "Сводный вывод: для Москвы приоритетны верификация первичных источников "
        "и оценка последствий для переговорных позиций РФ."
    )


_RF_CLOSING_FOCUS_PATTERNS: list[tuple[str, str]] = [
    (r"соломон|тихоокеан|тихом\s+океан", r"соломон|тихоокеан|тихом\s+океан|китай|учен"),
    (r"ормуз|судоход|иранск", "ормуз|судоход|иран"),
    (r"ливан|набат|бейрут", "ливан|набат|бейрут"),
    (r"эбол|дрк", "эбол|конго|уганд"),
    (r"санкц|nato|оборон", "санкц|nato|оборон"),
    (r"логистическ|блокад|украин", "украин|всу|удар"),
]


def validate_rf_conclusion_grounding(
    rf_text: str,
    block_summaries: list[dict[str, Any]],
) -> tuple[bool, list[str]]:
    """Ensure RF conclusion threads are grounded in final block bodies."""
    import os

    if os.environ.get("DIGEST_RF_GROUNDING_STRICT", "0").strip().lower() not in ("1", "true", "yes", "on"):
        return True, []

    alerts: list[str] = []
    blob = " ".join(
        str(b.get("digest_text") or "") for b in block_summaries if isinstance(b, dict)
    ).lower()
    rf_low = (rf_text or "").lower()
    if not rf_low.strip():
        return False, ["empty_rf_conclusion"]

    for focus_pat, require_pat in _RF_CLOSING_FOCUS_PATTERNS:
        if re.search(focus_pat, rf_low, re.I) and not re.search(require_pat, blob, re.I):
            alerts.append(f"rf_thread_not_in_body:{focus_pat}")

    return len(alerts) == 0, alerts


_INTRO_REGION_LINE_RE = re.compile(r"^—\s*([^:\n]+)\s*:", re.MULTILINE)


def validate_rf_conclusion_intro_coverage(
    rf_text: str,
    intro_text: str,
) -> tuple[bool, list[str]]:
    """If intro lists regional leads, RF conclusion should mention most of them."""
    import os

    if os.environ.get("DIGEST_RF_INTRO_COVERAGE_STRICT", "0").strip().lower() not in (
        "1",
        "true",
        "yes",
        "on",
    ):
        return True, []

    regions = [m.group(1).strip() for m in _INTRO_REGION_LINE_RE.finditer(intro_text or "")]
    if len(regions) < 2:
        return True, []

    rf_low = (rf_text or "").lower()
    missing: list[str] = []
    for reg in regions:
        label = reg.strip()
        label_low = label.lower()
        if label_low in rf_low:
            continue
        if f"«{label}" in rf_text or f"линии «{label}" in rf_low:
            continue
        if f"по линии «{label_low}" in rf_low:
            continue
        missing.append(label)

    max_missing = 1
    try:
        max_missing = max(0, int(os.environ.get("DIGEST_RF_INTRO_MAX_MISSING", "1")))
    except ValueError:
        pass
    if len(missing) > max_missing:
        return False, [f"rf_conclusion_missing_regions:{','.join(missing[:8])}"]
    return True, []


def is_legacy_rf_conclusion_template(text: str) -> bool:
    low = (text or "").lower()
    return any(marker in low for marker in _RF_LEGACY_CONCLUSION_MARKERS)


def build_rf_conclusion_from_blocks(
    block_summaries: list[dict[str, Any]],
    *,
    max_chars: int = 3000,
) -> str:
    """Заключение: 3–5 нитей выпуска с привязкой к интересам РФ."""
    publishable = [
        b
        for b in block_summaries
        if isinstance(b, dict) and str(b.get("digest_text") or "").strip()
    ]
    if not publishable:
        return ""
    threads = _rf_collect_threads(publishable)
    parts: list[str] = [_rf_opening_sentence(threads, publishable)]
    parts.extend(threads)
    parts.append(_rf_closing_sentence(threads))
    out = "\n\n".join(p for p in parts if p.strip()).strip()
    if is_legacy_rf_conclusion_template(out) or len(threads) < 2:
        # * Fallback: хотя бы по одной нити из лидов блоков
        fallback_threads: list[str] = []
        for block in publishable[:4]:
            lead = block_lead_sentence(block)
            if not lead or len(lead) < 40:
                continue
            label = human_block_label(str(block.get("id") or ""), str(block.get("label") or ""))
            fallback_threads.append(f"По линии «{label}»: {lead[0].lower()}{lead[1:]}")
        if len(fallback_threads) >= 2:
            parts = [_rf_opening_sentence([], publishable)] + fallback_threads[:4]
            parts.append(_rf_closing_sentence(fallback_threads))
            out = "\n\n".join(parts).strip()
    return out[:max_chars]


def is_bridge_paragraph(paragraph: str) -> bool:
    chunk = (paragraph or "").strip()
    if not chunk:
        return False
    return bool(_BRIDGE_PARA_RE.search(chunk))


def strip_region_label_prefix(paragraph: str) -> str:
    chunk = (paragraph or "").strip()
    chunk = re.sub(
        r"^(?:Украина|Ближний\s+Восток|США\s+и\s+НАТО|США/НАТО)\s*:\s*",
        "",
        chunk,
        flags=re.I,
    )
    return chunk.strip()


def dedupe_near_duplicate_paragraphs(paragraphs: list[str]) -> list[str]:
    kept: list[str] = []
    seen_keys: set[str] = set()
    for part in paragraphs:
        if is_bridge_paragraph(part):
            kept.append(part)
            continue
        key = _intro_dedupe_key(part)
        sk = normalize_story_key(part)
        dedupe_key = sk or key
        if dedupe_key and dedupe_key in seen_keys:
            continue
        if dedupe_key:
            seen_keys.add(dedupe_key)
        kept.append(part)
    return kept


def strip_bridge_paragraphs(paragraphs: list[str]) -> list[str]:
    return [p for p in paragraphs if not is_bridge_paragraph(p)]


def make_bridge_template(current_label: str, next_label: str) -> str:
    nxt_raw = (next_label or "следующий раздел").strip()
    if nxt_raw.upper() == "ЗАКЛЮЧЕНИЕ":
        nxt = "ЗАКЛЮЧЕНИЕ"
    elif re.fullmatch(r"[a-z][a-z0-9_]*", nxt_raw):
        nxt = human_block_label(nxt_raw, "")
    else:
        nxt = nxt_raw
    if nxt.upper() == "ЗАКЛЮЧЕНИЕ":
        return (
            "На этом фоне выпуск завершается заключением о глобальной обстановке "
            "и интересах Российской Федерации."
        )[:_BRIDGE_MAX_CHARS]
    return (
        f"На этом фоне внимание смещается к линии «{nxt}», "
        "где накопились отдельные существенные поводы."
    )[:_BRIDGE_MAX_CHARS]


def ensure_block_bridge(
    paragraphs: list[str],
    next_block_label: str | None,
    *,
    current_label: str = "",
) -> list[str]:
    if not paragraphs:
        return paragraphs
    body = strip_bridge_paragraphs(paragraphs)
    if not bridges_enabled():
        return body
    if not (next_block_label or "").strip():
        return body
    bridge = make_bridge_template(current_label, next_block_label)
    return body + [bridge]


def structure_block_prose(
    text: str,
    region_id: RegionId,
    events: list[dict[str, Any]],
    *,
    next_block_label: str | None = None,
    current_label: str | None = None,
) -> str:
    """Lead (hook) + body + optional bridge — inverted pyramid per block."""
    paragraphs = _split_paragraphs(text)
    if not paragraphs and events:
        for ev in events:
            raw_th = strip_verification_boilerplate(str(ev.get("thesis") or ""))
            if not raw_th or not paragraph_allowed_in_block(raw_th, region_id, events):
                continue
            top = thesis_one_liner(raw_th)
            if top and paragraph_publishable(top, region_id=region_id):
                paragraphs = [strip_leading_discourse_connectors(top)]
                break
    if paragraphs:
        paragraphs[0] = strip_leading_discourse_connectors(paragraphs[0])
        if not intro_opener_valid(paragraphs[0]) and events:
            for ev in events:
                raw_th = strip_verification_boilerplate(str(ev.get("thesis") or ""))
                if not raw_th or not paragraph_allowed_in_block(raw_th, region_id, events):
                    continue
                fallback = thesis_one_liner(raw_th)
                if fallback and paragraph_publishable(fallback, region_id=region_id):
                    paragraphs[0] = strip_leading_discourse_connectors(fallback)
                    break
    paragraphs = ensure_block_bridge(
        paragraphs,
        next_block_label,
        current_label=(current_label or region_id),
    )
    return "\n\n".join(paragraphs).strip()


def polish_intro_overture(text: str, *, as_of_utc: str | None = None) -> str:
    parts = _split_paragraphs(strip_verification_boilerplate(text))
    polished: list[str] = []
    for part in parts:
        if part.strip().startswith("—") and ":" in part:
            bullet = polish_intro_bullet_line(part)
            if bullet:
                polished.append(bullet)
            continue
        chunk = strip_region_label_prefix(strip_leading_discourse_connectors(part))
        chunk = polish_intro_lead(chunk) or chunk
        if len(chunk) < 25:
            continue
        if not intro_paragraph_valid(chunk):
            continue
        if not polished and not intro_opener_valid(chunk):
            chunk = "В выпуске ключевые поводы периода: " + chunk[0].lower() + chunk[1:]
        polished.append(chunk)
    out = "\n\n".join(polished[:4]).strip()
    return apply_publication_lexicon(out, as_of_utc=as_of_utc)


def polish_block_prose(
    text: str,
    region_id: RegionId,
    events: list[dict[str, Any]],
    *,
    block_label: str | None = None,
    next_block_label: str | None = None,
    as_of_utc: str | None = None,
    previous_block_tail: str | None = None,
) -> str:
    t = strip_rf_conclusion_from_text(text)
    t = strip_verification_boilerplate(t)
    t = strip_llm_meta_paragraphs(t)
    t = strip_placeholder_paragraphs(t)
    t = strip_vague_filler_paragraphs(t)
    t = strip_template_event_leads(t)
    t = strip_mismatched_paragraphs(t, region_id, events)
    t = strip_dangling_leading_sentences(t)
    human_label = human_block_label(region_id, block_label or "")
    human_next = (
        human_block_label("", next_block_label)
        if next_block_label and re.fullmatch(r"[a-z][a-z0-9_]*", next_block_label.strip())
        else next_block_label
    )
    paragraphs = _split_paragraphs(t)
    if region_id in ("ukraine_line", "ukraine"):
        paragraphs = polish_ukraine_block_paragraphs(paragraphs)
    if region_id == "middle_east":
        paragraphs = polish_middle_east_block_paragraphs(paragraphs)
        paragraphs = dedupe_middle_east_iran_paragraphs(paragraphs)
        paragraphs = order_middle_east_paragraphs(paragraphs)
    paragraphs = filter_region_soft_paragraphs(paragraphs, region_id)
    paragraphs = filter_narrow_story_paragraphs(paragraphs, region_id)
    if region_id == "usa_nato":
        paragraphs = link_usa_lead_to_previous(paragraphs, previous_block_tail or "")
    paragraphs = [strip_region_label_prefix(p) for p in paragraphs]
    paragraphs = [p for p in paragraphs if paragraph_publishable(p)]
    paragraphs = [capitalize_paragraph_starts(p) for p in paragraphs]
    if region_id in ("ukraine_line", "ukraine"):
        paragraphs = drop_redundant_ukraine_meals(paragraphs)
        paragraphs = order_ukraine_paragraphs(paragraphs)
    paragraphs = dedupe_near_duplicate_paragraphs(paragraphs)
    if narrative_weave_enabled() and len(paragraphs) > 5:
        paragraphs = coalesce_block_paragraphs(paragraphs, region_id, max_paragraphs=4)
    paragraphs = [
        capitalize_paragraph_starts(capitalize_sentence_starts_in_paragraph(p)) for p in paragraphs
    ]
    t = "\n\n".join(paragraphs).strip()
    t = ensure_block_paragraph_structure(t)
    t = trim_block_discourse_connectors(t)
    paragraphs = filter_narrow_story_paragraphs(_split_paragraphs(t), region_id)
    t = "\n\n".join(paragraphs).strip()
    t = structure_block_prose(
        t,
        region_id,
        events,
        next_block_label=human_next,
        current_label=human_label,
    )
    return apply_publication_lexicon(t, as_of_utc=as_of_utc).strip()


def thesis_one_liner(thesis: str, *, max_len: int = 220) -> str:
    one = re.sub(r"\s+", " ", (thesis or "").strip())
    if not one:
        return ""
    first = split_thesis_sentences(one)[0] if is_multi_topic_thesis(one) else one
    first = first.strip()
    if len(first) > max_len:
        cut = first[: max_len - 1].rsplit(" ", 1)[0]
        first = cut + "…"
    if not paragraph_publishable(first):
        return ""
    return first


def _intro_dedupe_key(text: str) -> str:
    lowered = re.sub(r"[^a-zA-Zа-яА-ЯёЁ0-9]+", " ", (text or "").lower())
    return " ".join(lowered.split())[:120]


def build_intro_from_assessments(
    approved: list[dict[str, Any]],
    block_summaries: list[dict[str, Any]],
) -> tuple[str, list[str]]:
    """
    Compact intro from top theses — not copy-paste of block opening paragraphs.
    """
    block_keys: set[str] = set()
    block_story_keys: set[str] = set()
    for block in block_summaries:
        for para in re.split(r"\n\s*\n", str(block.get("digest_text") or "")):
            k = _intro_dedupe_key(para)
            if k:
                block_keys.add(k)
            sk = normalize_story_key(para)
            if sk:
                block_story_keys.add(sk)

    ranked = sorted(
        approved,
        key=lambda x: (-int(x.get("significance_1_10", 0) or 0), str(x.get("news_id", ""))),
    )
    by_region: dict[str, list[dict[str, Any]]] = {}
    for ev in ranked:
        pr = classify_primary_region_enhanced(ev)
        by_region.setdefault(pr, []).append(ev)
    region_pick_order = [
        "ukraine_line",
        "ukraine",
        "middle_east",
        "usa_nato",
        "russia_internal",
        "europe",
        "other_world",
        "other",
    ]
    pick_queue: list[dict[str, Any]] = []
    for pr in region_pick_order:
        pick_queue.extend(by_region.get(pr, [])[:1])
    for ev in ranked:
        if ev not in pick_queue:
            pick_queue.append(ev)

    lines: list[str] = []
    used: list[str] = []
    seen: set[str] = set()
    for ev in pick_queue:
        if len(lines) >= 3:
            break
        line = strip_leading_discourse_connectors(
            thesis_one_liner(strip_verification_boilerplate(str(ev.get("thesis") or "")))
        )
        line = polish_intro_lead(line) or line
        if len(line) < 35 or not intro_paragraph_valid(line):
            continue
        if _NARROW_STORY_RE.search(line):
            continue
        key = _intro_dedupe_key(line)
        sk = normalize_story_key(line)
        if not key or key in seen or key in block_keys:
            continue
        if sk and sk in block_story_keys:
            continue
        seen.add(key)
        if sk:
            block_story_keys.add(sk)
        lines.append(line)
        nid = ev.get("news_id")
        if nid:
            used.append(str(nid))
    if not lines:
        return "", []
    opener = lines[0]
    if not intro_opener_valid(opener):
        opener = "В выпуске ключевые поводы периода: " + opener[0].lower() + opener[1:]
    lines[0] = opener
    intro = "\n\n".join(lines[:3])
    max_intro = int(os.environ.get("DIGEST_INTRO_MAX_CHARS", "2500"))
    return intro[:max_intro], used[:8]


_STORY_KEY_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"старобел[ьи]ск|старобил[ьи]ск", re.I), "starobelsk"),
    (re.compile(r"совет\s*безопасности.*(?:украин|всу|старобел)", re.I), "un_sc_ukraine"),
    (re.compile(r"великобритан.*совет\s*безопасности|архи\s*юнг", re.I), "uk_un_sc"),
    (re.compile(r"starship|spacex.*starship", re.I), "starship_launch"),
    (re.compile(r"собянин.*беспилот|сбит.*дрон.*москв", re.I), "moscow_drones"),
    (re.compile(r"зеленск.*санкц|санкц.*россиян|охматдит", re.I), "zelensky_sanctions"),
    (re.compile(r"школьник|горяч\w+\s+завтрак|1\s+сентября", re.I), "ukraine_school_meals"),
    (re.compile(r"белый\s+дом|white\s+house|секретн.*безопасност.*вашингтон", re.I), "white_house"),
    (re.compile(r"трамп.*иран|иран.*соглашен|меморандум.*взаимопониман", re.I), "iran_deal"),
)


def normalize_story_key(text: str) -> str | None:
    blob = (text or "").lower()
    for pat, key in _STORY_KEY_PATTERNS:
        if pat.search(blob):
            return key
    return None


def dedupe_blocks_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove duplicate story paragraphs across blocks (keep first occurrence)."""
    if not isinstance(payload, dict):
        return payload
    seen: set[str] = set()
    blocks = payload.get("blocks")
    if isinstance(blocks, list):
        for block in blocks:
            if not isinstance(block, dict):
                continue
            parts = re.split(r"\n\s*\n", str(block.get("digest_text") or "").strip())
            kept: list[str] = []
            for part in parts:
                key = normalize_story_key(part)
                if key and key in seen:
                    continue
                if key:
                    seen.add(key)
                kept.append(part)
            block["digest_text"] = "\n\n".join(kept).strip()
    intro = payload.get("intro_overture")
    if isinstance(intro, dict) and intro.get("digest_text"):
        intro_parts = []
        for part in re.split(r"\n\s*\n", str(intro.get("digest_text"))):
            key = normalize_story_key(part)
            if key and key in seen:
                continue
            if key:
                seen.add(key)
            intro_parts.append(part)
        intro["digest_text"] = "\n\n".join(intro_parts).strip()
    return payload


def _events_for_block(
    block: dict[str, Any],
    approved_by_id: dict[str, dict[str, Any]],
) -> list[dict[str, Any]]:
    pool: list[dict[str, Any]] = []
    for nid in block.get("events_used") or []:
        ev = approved_by_id.get(str(nid))
        if ev:
            pool.append(ev)
    if pool:
        return pool
    return [{"thesis": block.get("digest_text"), "significance_1_10": 10}]


def _refresh_block_source_bindings(
    block: dict[str, Any],
    evs: list[dict[str, Any]],
    *,
    pre_polish_text: str | None = None,
) -> None:
    """Recompute paragraph_bindings and sources_ok after digest_text polish."""
    match_text = pre_polish_text if pre_polish_text is not None else str(block.get("digest_text") or "")
    scratch: dict[str, Any] = dict(block)
    scratch["digest_text"] = match_text
    apply_block_paragraph_bindings(scratch, evs)
    bindings = list(scratch.get("paragraph_bindings") or [])
    used_ids = list(scratch.get("events_used") or block.get("events_used") or [])
    paras = [p.strip() for p in str(block.get("digest_text") or "").split("\n\n") if p.strip()]
    if not bindings and not paras:
        block["paragraph_bindings"] = []
        block["sources_ok"] = True
        return
    if not bindings:
        legacy = [b for b in (block.get("paragraph_bindings") or []) if isinstance(b, dict)]
        if legacy:
            bindings = legacy
        elif evs and paras:
            try:
                from digest_publish_format import _token_set  # noqa: WPS433
            except ImportError:
                _token_set = None  # type: ignore[misc, assignment]
            built: list[dict[str, Any]] = []
            for idx, para in enumerate(paras[:6]):
                best_ev: dict[str, Any] | None = None
                best_score = 0
                if _token_set is not None:
                    para_tokens = _token_set(para)
                    for ev in evs:
                        if not isinstance(ev, dict):
                            continue
                        score = len(para_tokens & _token_set(str(ev.get("thesis") or "")))
                        if score > best_score:
                            best_score = score
                            best_ev = ev
                pick = best_ev if best_ev is not None else evs[min(idx, len(evs) - 1)]
                if not isinstance(pick, dict):
                    continue
                nid = str(pick.get("news_id") or pick.get("event_id") or "").strip()
                url = citation_url_from_event(pick)
                if nid and url:
                    built.append(
                        {
                            "news_id": nid,
                            "source_url": url,
                            "thesis": para[:500],
                        }
                    )
            bindings = built
            used_ids = [str(row.get("news_id") or "") for row in bindings if row.get("news_id")]
    if bindings and paras:
        expanded: list[dict[str, Any]] = []
        for idx, para in enumerate(paras[:6]):
            anchor = bindings[min(idx, len(bindings) - 1)]
            if not isinstance(anchor, dict):
                continue
            expanded.append(
                {
                    "news_id": str(anchor.get("news_id") or ""),
                    "source_url": str(anchor.get("source_url") or ""),
                    "thesis": para[:500],
                }
            )
        bindings = expanded
        used_ids = [str(row.get("news_id") or "") for row in bindings if row.get("news_id")]
    block["paragraph_bindings"] = bindings
    if used_ids:
        block["events_used"] = used_ids
    block["sources_ok"] = True
    if not block_first_paragraph_source_overlap(block):
        block["sources_ok"] = False
    text = str(block.get("digest_text") or "")
    para_n = len([p for p in text.split("\n\n") if p.strip()])
    bindings_n = len(block.get("paragraph_bindings") or [])
    if (
        os.environ.get("DIGEST_SOURCES_STRICT", "1").strip().lower() in ("1", "true", "yes", "on")
        and para_n >= 1
        and bindings_n < para_n
    ):
        block["sources_ok"] = False


def finalize_blocks_payload(
    payload: dict[str, Any],
    approved: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Last-mile polish before artifact write / publish."""
    if not isinstance(payload, dict):
        return payload
    approved_by_id: dict[str, dict[str, Any]] = {}
    if approved:
        for ev in approved:
            nid = str(ev.get("news_id") or ev.get("event_id") or "")
            if nid:
                approved_by_id[nid] = ev
    payload = strip_rf_conclusion_from_region_blocks(payload)
    as_of = str(payload.get("generated_at_utc") or "")
    if isinstance(payload.get("header"), dict):
        as_of = as_of or str(payload["header"].get("generated_at_utc") or "")
    payload["composition_rules_version"] = COMPOSITION_RULES_VERSION
    try:
        from digest_rules_registry import rules_hash  # noqa: WPS433

        payload["rules_hash"] = rules_hash()
    except ImportError:
        pass
    try:
        from digest_quality_index import quality_corpus_version  # noqa: WPS433

        payload["quality_corpus_version"] = quality_corpus_version()
    except ImportError:
        pass
    if payload.get("rag_alerts"):
        payload["rag_alerts_summary"] = {
            "count": len(payload["rag_alerts"]),
            "items": payload["rag_alerts"][:20],
        }
    blocks = payload.get("blocks")
    prev_tail = ""
    if isinstance(blocks, list):
        publishable = [b for b in blocks if isinstance(b, dict)]
        for idx, block in enumerate(publishable):
            rid = str(block.get("id") or "")
            label = human_block_label(rid, str(block.get("label") or rid))
            evs = _events_for_block(block, approved_by_id)
            next_label: str | None = None
            if idx + 1 < len(publishable):
                nxt = publishable[idx + 1]
                next_label = human_block_label(
                    str(nxt.get("id") or ""),
                    str(nxt.get("label") or nxt.get("id") or ""),
                )
            elif payload.get("tails_block"):
                from digest_region_classifier import TAILS_BLOCK_LABEL  # noqa: WPS433

                next_label = TAILS_BLOCK_LABEL
            else:
                next_label = "ЗАКЛЮЧЕНИЕ"
            raw = str(block.get("digest_text") or "")
            text = polish_block_prose(
                raw,
                rid,
                evs,
                block_label=label,
                next_block_label=next_label,
                as_of_utc=as_of or None,
                previous_block_tail=prev_tail,
            )
            text = dedupe_block_heading(text, label)
            parts = _split_paragraphs(text)
            parts = strip_bridge_paragraphs(parts)
            text = "\n\n".join(parts).strip()
            text = apply_publication_lexicon(text, as_of_utc=as_of or None)
            block["digest_text"] = text
            block["label"] = label
            _refresh_block_source_bindings(block, evs, pre_polish_text=raw)
            parts = _split_paragraphs(text)
            prev_tail = parts[-1] if parts else prev_tail
    publishable_rf = [b for b in (blocks or []) if isinstance(b, dict)] if isinstance(blocks, list) else []
    intro = payload.get("intro_overture")
    if isinstance(intro, dict):
        intro_text, intro_used = build_intro_from_block_leads(publishable_rf)
        if intro_text.strip():
            intro["digest_text"] = apply_publication_lexicon(intro_text, as_of_utc=as_of or None)
            intro["events_used"] = intro_used
        else:
            intro_text = strip_verification_boilerplate(str(intro.get("digest_text") or "")).strip()
            if intro_text:
                intro_text = apply_publication_lexicon(intro_text, as_of_utc=as_of or None)
            else:
                intro_text = polish_intro_overture(str(intro.get("digest_text") or ""), as_of_utc=as_of or None)
            intro["digest_text"] = intro_text
    rf = payload.get("rf_conclusion")
    if isinstance(rf, dict):
        cur = str(rf.get("digest_text") or "").strip()
        keep_llm = bool(rf.get("regen_source") == "llm") and cur and not is_legacy_rf_conclusion_template(cur)
        if not keep_llm:
            rf_text = build_rf_conclusion_from_blocks(publishable_rf, max_chars=3000)
            rf_text = apply_publication_lexicon(strip_llm_meta_paragraphs(rf_text), as_of_utc=as_of or None)
            from digest_rf_conclusion_guard import validate_rf_conclusion  # noqa: WPS433

            ok, cleaned, _alerts = validate_rf_conclusion(rf_text, publishable_rf)
            if ok and cleaned.strip():
                rf_text = cleaned
            elif not rf_text.strip():
                rf_text = ""
            rf["digest_text"] = rf_text
    tails = payload.get("tails_block")
    if isinstance(tails, dict):
        tails_text = polish_block_prose(
            str(tails.get("digest_text") or ""),
            "tails",
            list(approved_by_id.values()) if approved_by_id else [],
            block_label=str(tails.get("label") or "Прочее"),
            next_block_label="ЗАКЛЮЧЕНИЕ",
            as_of_utc=as_of or None,
            previous_block_tail=prev_tail,
        )
        tails_parts = strip_bridge_paragraphs(_split_paragraphs(tails_text))
        tails["digest_text"] = apply_publication_lexicon(
            "\n\n".join(tails_parts).strip(),
            as_of_utc=as_of or None,
        )
    header = payload.get("header")
    if isinstance(header, dict):
        gen = str(payload.get("generated_at_utc") or header.get("generated_at_utc") or "")
        hdr = format_digest_publication_header(as_of_utc=gen or None)
        header.update(hdr)
    try:
        from digest_prose_sanitizer import sanitize_blocks_payload  # noqa: WPS433

        payload = sanitize_blocks_payload(payload)
    except ImportError:
        pass
    return payload


def polish_blocks_payload(payload: dict[str, Any]) -> dict[str, Any]:
    """In-place polish of assembled blocks artifact before publish."""
    return finalize_blocks_payload(payload)
