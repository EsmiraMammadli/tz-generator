"""YAML data fayllarının yüklənməsi və mətn uyğunlaşdırma köməkçiləri."""
from __future__ import annotations

import difflib
import re
from functools import lru_cache
from typing import Any, Optional

import yaml

from . import i18n
from .config import ROOT

DATA = ROOT / "data"
_AZ = str.maketrans("əıöüşçğ", "eiouscg")


def _load(name: str) -> Any:
    with open(DATA / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


@lru_cache
def _modules_file_l(lang: str) -> dict:
    return i18n.loc(_load("modules.yaml"), lang)


@lru_cache
def _templates_l(lang: str) -> dict:
    return i18n.loc(_load("templates.yaml"), lang)


@lru_cache
def _questions_l(lang: str) -> dict:
    return i18n.loc(_load("questions.yaml"), lang)


# cari dilə (i18n.cur()) görə lokallaşdırılmış data
def _modules_file() -> dict:
    return _modules_file_l(i18n.cur())


def _templates() -> dict:
    return _templates_l(i18n.cur())


def _questions() -> dict:
    return _questions_l(i18n.cur())


@lru_cache
def _knowledge_l(lang: str) -> dict:
    return i18n.loc(_load("knowledge.yaml"), lang)


def knowledge(lang: str | None = None) -> dict:
    return _knowledge_l(lang or i18n.cur())


def explain(text: str) -> Optional[str]:
    """«X nədir?» tipli sualda glossary-dən qısa izah (açarsız rejim və LLM kontekstidir). Tapılmazsa None."""
    t = fold(text)
    best, best_len = None, 0
    for g in knowledge().get("glossary", []):
        for kw in g.get("kw", []):
            if kw_in(kw, t) and len(kw) > best_len:
                best, best_len = g["text"], len(kw)
    return best


def reload() -> None:
    _knowledge_l.cache_clear()
    for f in (_modules_file_l, _templates_l, _questions_l):
        f.cache_clear()


# ---------- mətn normallaşdırma ----------
def norm(s: str) -> str:
    s = str(s).replace("İ", "i").replace("I", "ı").lower()
    s = re.sub(r"[^\w\s+@.\-]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def fold(s: str) -> str:
    """Diakritiksiz forma: telefonda ə/ı/ş yazmayanlar üçün."""
    return norm(s).translate(_AZ)


def fuzzy_kw(kw: str, text_folded: str) -> bool:
    """Yazı səhvi: tək sözlü açar söz (≥5 hərf) mətndəki sözə çox oxşayırsa (məs. «magza» ≈ «magaza»). Yalnız dəqiq uyğunluq tapılmayanda istifadə olunur."""
    k = fold(kw)
    if " " in k or len(k) < 5:
        return False
    for tok in re.findall(r"\w+", text_folded):
        if abs(len(tok) - len(k)) <= 2 and len(tok) >= 4 and difflib.SequenceMatcher(None, k, tok).ratio() >= 0.84:
            return True
    return False


def kw_in(kw: str, text_folded: str) -> bool:
    k = fold(kw)
    if " " in k or len(k) <= 2:
        return re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text_folded) is not None
    return any(t == k or (len(k) >= 3 and t.startswith(k)) for t in text_folded.split())


def kw_strict(kw: str, text_folded: str) -> bool:
    """Sərt uyğunluq: 3-4 hərfli açar söz yalnız tam söz kimi («iki» ≠ «ikiside»); uzunlar şəkilçi üçün prefiks ola bilər.
    «Əlavə» sahə uzun cavabdan çıxarılanda uydurmanın qarşısını almaq üçün."""
    k = fold(kw)
    if " " in k or len(k) <= 2:
        return re.search(rf"(?<!\w){re.escape(k)}(?!\w)", text_folded) is not None
    return any(t == k or (len(k) >= 5 and t.startswith(k)) for t in text_folded.split())


# ---------- modullar ----------
def pricing() -> dict:
    return _modules_file()["pricing"]


def base_requirements() -> dict:
    return _modules_file()["base_requirements"]


def service_requirements() -> dict:
    return _modules_file().get("service_requirements", {})


def heavy_modules() -> set[str]:
    return set(_modules_file().get("heavy_modules", []))


def analytics_requirements() -> dict:
    return _modules_file().get("analytics_requirements", {})


def modules() -> dict[str, dict]:
    return {m["id"]: m for m in _modules_file()["modules"]}


def module(mid: str) -> Optional[dict]:
    return modules().get(mid)


def module_title(mid: str) -> str:
    m = module(mid)
    return m["title"] if m else mid


def match_module(text: str) -> Optional[str]:
    """Mətndə modul açar sözü varsa onun id-sini qaytarır (ən uzun açar söz qalib)."""
    t = fold(text)
    best, best_len = None, 0
    for mid, m in modules().items():
        for kw in m.get("kw", []):
            if kw_in(kw, t) and len(kw) > best_len:
                best, best_len = mid, len(kw)
    return best


# ---------- şablonlar ----------
def template(site_type_value: str) -> Optional[dict]:
    return _templates().get(site_type_value)


# ---------- sahələr ----------
def flow() -> list[str]:
    return _questions()["flow"]


def fields() -> dict[str, dict]:
    return _questions()["fields"]


def field(fid: str) -> Optional[dict]:
    return fields().get(fid)


def option_by_label(fid: str, label: Any) -> Optional[dict]:
    """Etiketə görə seçim. Dil dəyişəndən sonra da (saxlanmış etiket başqa dildə ola bilər) eyni seçim tapılır."""
    f = field(fid) or {}
    if not isinstance(label, str):
        return None
    n = fold(label)
    opts = f.get("options", [])
    for o in opts:
        if fold(o["label"]) == n:
            return o
    for lang in i18n.LANGS:  # başqa dildəki etiket: eyni indeksdəki cari dil seçimi
        if lang == i18n.cur():
            continue
        other = (_questions_l(lang)["fields"].get(fid) or {}).get("options", [])
        for i, o in enumerate(other):
            if i < len(opts) and fold(o["label"]) == n:
                return opts[i]
    return None


def relocalize_value(fid: str, label: Any, lang: str) -> Any:
    """Saxlanmış seçim etiketini `lang` dilinə çevirir (tapılmazsa olduğu kimi qalır: sərbəst mətn)."""
    if not isinstance(label, str):
        return label
    f = field(fid) or {}
    if f.get("type") not in ("choice", "languages"):
        return label
    opt = option_by_label(fid, label)
    if not opt:
        return label
    opts = f.get("options", [])
    idx = opts.index(opt)
    target = (_questions_l(lang)["fields"].get(fid) or {}).get("options", [])
    return target[idx]["label"] if idx < len(target) else label


def field_text(fid: str, key: str, service: Optional[str]) -> str:
    """Sahənin mətni; xidmətə xas yazı (`by_service`) varsa onu qaytarır."""
    f = field(fid) or {}
    over = (f.get("by_service") or {}).get(service or "", {})
    return over.get(key) or f.get(key, "")


def service_cfg(block: str, service: Optional[str]) -> dict:
    """structure_question / page_content_question: xidmətə görə mətn üstünlüyü (erp_crm, mobile) əsas mətni əvəz edir."""
    base = dict(questions_cfg()[block])
    over = (base.pop("by_service", None) or {}).get(service or "", {})
    base.update(over)
    return base


def service_label(value: Optional[str]) -> str:
    for o in (field("service") or {}).get("options", []):
        if o["value"] == value:
            return o["label"]
    return value or ""


def questions_cfg() -> dict:
    return _questions()
