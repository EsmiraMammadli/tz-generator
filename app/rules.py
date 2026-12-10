"""Qaydalar: şablon tətbiqi, asılılıqlar, büdcə/vaxt hesablaması, ziddiyyət yoxlaması.
LLM heç vaxt qiymət və ya saat yazmır: hamısı burada və data/modules.yaml-dan gəlir."""
from __future__ import annotations

import hashlib
import math
import re
from typing import Any, Iterable, Optional

from . import catalog, config, i18n
from .schemas import CustomItem, FieldValue, Module, Page, Source, TZState

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]{2,}$")
LANG_WORDS = {
    "az": ["az", "azərbaycan", "azərbaycanca", "azeri", "azerbaijani", "азербайджан"],
    "en": ["en", "ingilis", "ingiliscə", "english", "английск", "англ"],
    "ru": ["ru", "rus", "rusca", "russian", "русск", "русский"],
    "tr": ["tr", "türk", "türkcə", "turkish", "турецк"],
}


# ---------- dillər ----------
def parse_languages(text: str) -> list[str]:
    t = catalog.fold(text)
    found = []
    for code, words in LANG_WORDS.items():
        if any(catalog.kw_in(w, t) for w in words):
            found.append(code)
    return found


def langs(state: TZState) -> list[str]:
    fv = state.fields.get("languages")
    if not fv:
        return ["az"]
    opt = catalog.option_by_label("languages", fv.value)
    if opt:
        return list(opt["value"])
    return parse_languages(str(fv.value)) or ["az"]


# ---------- rənglər ----------
HEX_RE = re.compile(r"(?<![\w#])#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})(?![\w])")


def parse_hex_colors(text: str, limit: int = 6) -> list[str]:
    """Mətndəki HEX rənglər (#RGB / #RRGGBB) böyük hərflə 6 rəqəmli formada, təkrarsız. Söz ilə yazılan rənglərdən HEX uydurulmur."""
    out: list[str] = []
    for m in HEX_RE.finditer(text or ""):
        h = m.group(1).upper()
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        c = "#" + h
        if c not in out:
            out.append(c)
    return out[:limit]


# ---------- sahə yoxlaması ----------
_NAME_RE = re.compile(r"^[^\W\d_]+(?:[ .'’\-][^\W\d_]+)*\.?$", re.UNICODE)
_PHONE_CHARS = re.compile(r"^\+?[\d\s().\-]+$")


def valid_person_name(value: str) -> bool:
    """Ad: yalnız hərflər (boşluq, defis, apostrof, nöqtə ola bilər), rəqəm və @ yoxdur, ən azı 2 hərf."""
    v = value.strip()
    letters = sum(ch.isalpha() for ch in v)
    return 2 <= letters and len(v) <= 80 and bool(_NAME_RE.match(v))


def normalize_phone(value: str) -> Optional[str]:
    """Telefon: yalnız rəqəm, boşluq, + ( ) - . ; 7-15 rəqəm. Hərf varsa və ya rəqəmlər aşkar saxtadırsa (0000000000, 994 00 000 00 00) etibarsızdır."""
    v = value.strip()
    if not _PHONE_CHARS.match(v):
        return None
    digits = re.sub(r"\D", "", v)
    if not 7 <= len(digits) <= 15 or len(set(digits)) < 4:
        return None
    return v


# ---------- mətn niyyəti (səhv yazılsa da): salam, «sonra göndərərəm», «yoxdur», «developer ilə dəqiqləşdirəcəm» ----------
_GREET_PREFIX = ("salam", "salm", "slm", "aleyk", "privet", "привет", "здравств", "zdravst", "hello", "hallo")
_GREET_EXACT = {"hi", "hey", "sal", "hola"}


def is_greeting(text: str) -> bool:
    """Yalnız salamlaşma («salam», «salam salam salmaaa», «hi»): sualın cavabı sayılmır."""
    toks = catalog.fold(text).split()
    return bool(toks) and len(toks) <= 4 and all(t in _GREET_EXACT or t.startswith(_GREET_PREFIX) for t in toks)


_LATER_WORDS = ("sonra", "sonradan", "later", "позже", "потом")
_LATER_VERBS = ("gonder", "deyer", "bildir", "verece", "verem", "teqdim", "atac", "yazar", "deqiq", "hazirla",
                "send", "tell", "provide", "later", "позже", "потом", "отправ", "скаж", "предостав")
_ALL_WORDS = ("onlar", "hamis", "butun", "all", "them", "остальн", "все")


def is_later(text: str) -> bool:
    """«sonra göndərərəm», «later», «позже»: qısa cavab; məzmun deyil, «sonra təqdim olunacaq» deməkdir."""
    f = catalog.fold(text)
    if len(f) > 70 or "?" in text:
        return False
    return any(t.startswith(_LATER_WORDS) for t in f.split()) and any(v in f for v in _LATER_VERBS)


def is_later_all(text: str) -> bool:
    return any(t.startswith(_ALL_WORDS) for t in catalog.fold(text).split())


def is_negative(text: str) -> bool:
    """«yoxdu», «yoxdur», «none», «нет» və ya qısa «istəmirəm»: «bu yoxdur» cavabı (link/e-poçt olmayan qısa mətn)."""
    f = catalog.fold(text)
    if len(f) > 120 or re.search(r"https?:|www\.|@|\.(az|com|ru|org|net)\b", f):
        return False
    if any(p_ in f for p_ in ("lazim deyil", "lazimdi deyil", "не нужно", "не надо", "not needed", "no need")):
        return True
    return any(t.startswith(("yoxd", "нет")) or t in ("yox", "none", "no", "net", "hec", "istemirem") for t in f.split())


def is_clarify_text(text: str) -> bool:
    """«developer ilə dəqiqləşdirəcəm» (yazı səhvi ilə də)."""
    f = catalog.fold(text)
    return len(f) < 60 and ("developer" in f or "deqiqles" in f or "dekiqles" in f or "clarify" in f or "уточн" in f)


def grounded(fid: str, value: str, text: str) -> bool:
    """Uzun cavabdan «əlavə» sahə çıxarılanda: dəyər həqiqətən müştərinin sözlərindən gəlir? (LLM uydurmasına qarşı.)
    Seçim sahələrində seçimin etiketi və ya açar sözü mətndə olmalıdır; dillərdə mətndə dil adı olmalıdır."""
    f = catalog.field(fid) or {}
    t = catalog.fold(text)
    ftype = f.get("type")
    if ftype == "languages":
        return bool(parse_languages(text))
    if ftype == "choice":
        opt = catalog.option_by_label(fid, value)
        if fid == "budget_range" and budget_option(text) == value:  # «büdcə 5000 AZN» → aralıq
            return True
        if opt and fid in ("audience", "deadline") and (match_option(fid, text) or {}).get("value", object()) == opt.get("value"):
            return True  # qaydalar mətndən eyni seçimi tapır (məs. «şirkətlərə və fərdi müştərilərə» → Hər ikisi)
        if opt:
            if catalog.fold(opt["label"]) in t:
                return True
            kws = opt.get("kw", [])
            return any(catalog.kw_strict(str(k), t) for k in kws) or any(catalog.fuzzy_kw(str(k), t) for k in kws)
        toks = {x for x in re.findall(r"\w+", catalog.fold(value)) if len(x) >= 4}  # «digər» (allow_other) mətn
        return bool(toks & set(re.findall(r"\w+", t))) if toks else True
    return True


def budget_option(text: str) -> Optional[str]:
    """«büdcə 5000 AZN» → «3000-8000 AZN» seçiminin etiketi. Yalnız «büdcə» sözünün yanında AZN/manat və ya valyutasız rəqəm olanda."""
    m = re.search(r"(?:büdc[əe]|budget|бюджет)\w*\W{0,12}?(\d[\d ]{2,7})\s*(azn|manat|₼|usd|eur|\$|€)?", text or "", re.IGNORECASE)
    if not m or (m.group(2) or "").lower() in ("usd", "eur", "$", "€"):
        return None
    n = int(re.sub(r"\D", "", m.group(1)))
    opts = (catalog.field("budget_range") or {}).get("options", [])
    if len(opts) < 4 or n <= 0:
        return None
    pick = opts[0] if n <= 1000 else opts[1] if n <= 3000 else opts[2] if n <= 8000 else opts[3]
    lab = pick["label"]
    return lab if isinstance(lab, str) else None


def phone_in(text: str) -> Optional[str]:
    """Uzun mətndən telefon nömrəsini çıxarır (ad və nömrə bir mesajda yazılıbsa)."""
    for m in re.finditer(r"\+?\d[\d\s().\-]{5,}\d", text or ""):
        p = normalize_phone(m.group(0))
        if p:
            return p
    return None


def coerce_field(fid: str, value: Any) -> Optional[str]:
    """LLM/istifadəçi dəyərini sahənin tipinə görə yoxlayır. Etibarsızdırsa None."""
    f = catalog.field(fid)
    if not f or value is None:
        return None
    if isinstance(value, (list, tuple)):
        value = ", ".join(str(v) for v in value)
    value = str(value).strip()
    if not value or len(value) > 500:
        return None
    ftype = f["type"]
    if ftype == "file":  # fayl yalnız yükləmə endpoint-i ilə gəlir; mətndən yalnız sahənin öz «yoxdur» cavabı qəbul olunur
        return value if f.get("default") and value == f["default"] else None
    if ftype == "email":
        if f.get("default") and value == f["default"]:  # «e-poçtla göndərməyin» düyməsi
            return value
        return value if EMAIL_RE.match(value) else None
    if ftype == "person_name":
        return value if valid_person_name(value) else None
    if ftype == "phone":
        return normalize_phone(value)
    if ftype == "text":
        check = f.get("validate")
        if check == "has_phone" and not phone_in(value):
            return None  # saytda göstəriləcək əlaqə məlumatında telefon olmalıdır
        if check == "address" and (sum(ch.isalpha() for ch in value) < 4 or is_greeting(value)):
            return None
        return value
    if ftype == "languages":
        codes = parse_languages(value)
        for o in f["options"]:
            if o["value"] == codes:
                return o["label"]
        if codes:
            return " + ".join(c.upper() for c in codes)
        return None
    # choice
    opt = catalog.option_by_label(fid, value)
    if opt:
        return opt["label"]
    opt = match_service(value) if fid == "service" else match_option(fid, value)
    if opt:
        return opt["label"]
    return value if f.get("allow_other") and len(value) <= 200 else None


def match_service(text: str) -> Optional[dict]:
    """Xidmət: açar sözlərə görə. «sayt», «shop» kimi qısa ümumi sözlər (veb-sayt) başqa xidmətin işarəsi olanda nəzərə alınmır
    («Saytımın SEO-su» → SEO). Uzunluqları yaxın olan iki xidmət qeyri-müəyyəndir: None (söhbət yenidən soruşur)."""
    f = catalog.field("service") or {}
    t = catalog.fold(text)
    scores: list[tuple[int, dict]] = []
    for o in f.get("options", []):
        hits = [len(kw) for kw in o.get("kw", []) if catalog.kw_in(kw, t)]
        if hits:
            scores.append((max(hits), o))
    if not scores:  # dəqiq uyğunluq yoxdur: yazı səhvlərinə dözümlü axtarış
        for o in f.get("options", []):
            hits = [len(kw) for kw in o.get("kw", []) if catalog.fuzzy_kw(kw, t)]
            if hits:
                scores.append((max(hits), o))
    if not scores:
        return None
    others = [s for s in scores if s[1]["value"] != "website"]
    if others:  # ümumi (qısa) veb-sayt sözləri başqa xidmət işarəsi olduqda saymır
        scores = others + [s for s in scores if s[1]["value"] == "website" and s[0] >= 8]
    scores.sort(key=lambda x: -x[0])
    if len(scores) > 1 and scores[0][0] - scores[1][0] <= 3 and scores[0][1] is not scores[1][1]:
        return None
    return scores[0][1]


def match_option(fid: str, text: str) -> Optional[dict]:
    """Açar sözə görə tək seçim tapılırsa qaytarır (qeyri-müəyyənlikdə None)."""
    f = catalog.field(fid) or {}
    t = catalog.fold(text)
    hits = [o for o in f.get("options", []) if any(catalog.kw_in(k, t) for k in o.get("kw", []))]
    if not hits:  # yazı səhvi
        hits = [o for o in f.get("options", []) if any(catalog.fuzzy_kw(k, t) for k in o.get("kw", []))]
    if len(hits) == 2 and fid == "audience":  # «şirkətlərə və fərdi müştərilərə» = Hər ikisi
        both = [o for o in f.get("options", []) if o.get("value") == "both"]
        if both and {h.get("value") for h in hits} == {"b2b", "b2c"}:
            return both[0]
    return hits[0] if len(hits) == 1 else None


def get(state: TZState, fid: str, default: Any = None) -> Any:
    fv = state.fields.get(fid)
    return fv.value if fv else default


def set_field(state: TZState, fid: str, value: str, source: Source, confidence: float = 1.0) -> None:
    state.fields[fid] = FieldValue(value=value, source=source, confidence=confidence)
    if fid in state.skipped:
        state.skipped.remove(fid)


def option_value(state: TZState, fid: str) -> Any:
    opt = catalog.option_by_label(fid, get(state, fid))
    return opt["value"] if opt else None


# ---------- struktur köməkçiləri ----------
def all_modules(state: TZState) -> Iterable[Module]:
    for p in state.structure.pages:
        yield from p.modules
    yield from state.structure.global_features


def has_module(state: TZState, mtype: str) -> bool:
    return any(m.type == mtype for m in all_modules(state))


def find_page(state: TZState, name: str) -> Optional[Page]:
    n = catalog.fold(name)
    for p in state.structure.pages:
        if catalog.fold(p.name) == n:
            return p
    for p in state.structure.pages:
        pn = catalog.fold(p.name)
        if n and (n in pn or pn in n):
            return p
    return None


def make_module(mtype: str, source: Source) -> Module:
    meta = catalog.module(mtype)
    return Module(type=mtype, description=meta["desc"] if meta else "", source=source,
                  kind="standard", estimated_hours=meta["hours"] if meta else None)


def add_custom(state: TZState, title: str, description: str = "", page: Optional[str] = None) -> CustomItem:
    """Kataloqda olmayan tələb: saatı uydurulmur, 'əl ilə qiymətləndirilməlidir'."""
    for c in state.custom_items:
        if catalog.fold(c.title) == catalog.fold(title):
            return c
    item = CustomItem(title=title.strip()[:120], description=description.strip()[:500], page=page)
    state.custom_items.append(item)
    target = find_page(state, page) if page else None
    mod = Module(type="custom", description=item.title, source="user", kind="custom", estimated_hours=None)
    if target:
        target.modules.append(mod)
    else:
        state.structure.global_features.append(mod)
    return item


def apply_template(state: TZState, site_type_value: str) -> None:
    tpl = catalog.template(site_type_value)
    if not tpl:
        return
    state.structure.pages = [
        Page(name=p["name"], purpose=p.get("purpose", ""), source="template",
             modules=[make_module(m, "template") for m in p.get("modules", [])])
        for p in tpl["pages"]
    ]
    state.structure.global_features = [make_module(m, "template") for m in tpl.get("global", [])]
    state.custom_items = []
    state.structure_confirmed = False
    state.structure_shown = False
    if tpl.get("custom_item"):
        add_custom(state, tpl["custom_item"], i18n.t("custom_item_desc"))


def ensure_requirements(state: TZState) -> None:
    """Asılılıq qaydaları: çoxdillilik və modul tələbləri avtomatik əlavə olunur."""
    g = state.structure.global_features
    if service_of(state) not in (None, "website"):
        return  # modul tələbləri (çoxdillilik, asılılıqlar) yalnız veb-sayt kataloqu üçündür
    multi = len(langs(state)) > 1
    present = next((m for m in g if m.type == "multilingual"), None)
    if multi and not present:
        g.append(make_module("multilingual", "calculated"))
    elif not multi and present and present.source != "user":
        g.remove(present)
    for _ in range(2):
        for m in list(all_modules(state)):
            meta = catalog.module(m.type) if m.kind == "standard" else None
            for req in (meta or {}).get("requires", []):
                if not has_module(state, req):
                    g.append(make_module(req, "calculated"))


# ---------- sahələrin tətbiq olunması ----------
SERVICES = ("website", "erp_crm", "mobile", "email", "support", "payment", "uiux", "seo", "branding")
STRUCTURE_SERVICES = ("website", "erp_crm", "mobile")  # struktur (səhifə/modul/ekran) ağacı olan xidmətlər


def service_of(state: TZState) -> Optional[str]:
    """Seçilmiş xidmət. Köhnə (xidmət sualından əvvəlki) sessiyalar veb-sayt sayılır. Hələ məlum deyilsə None."""
    v = option_value(state, "service")
    if isinstance(v, str):
        return v
    return "website" if "site_type" in state.fields else None


def structure_key(state: TZState) -> Optional[str]:
    """templates.yaml açarı: veb-saytda sayt növü, ERP/CRM və mobil tətbiqdə xidmətin özü."""
    svc = service_of(state)
    if svc == "website":
        v = option_value(state, "site_type")
        return v if isinstance(v, str) else None
    return svc if svc in STRUCTURE_SERVICES else None


def uses_structure(state: TZState) -> bool:
    return structure_key(state) is not None


def _service_ok(f: dict, state: TZState) -> bool:
    """`services:` açarı sahənin hansı xidmətlərdə soruşulduğunu göstərir. Açar yoxdursa yalnız veb-sayt (köhnə sahələr).
    Xidmət hələ seçilməyibsə hər şey tətbiq olunur: LLM ilk mesajdan xidmətlə yanaşı digər sahələri də çıxara bilsin;
    xidmət təyin olunanda uyğun gəlməyənlər prune_inapplicable ilə silinir."""
    svc = service_of(state)
    if svc is None:
        return True
    allowed = f.get("services", ["website"])
    return allowed == "all" or svc in allowed


def field_applicable(fid: str, state: TZState) -> bool:
    f = catalog.field(fid)
    if not f:
        return False
    if fid != "service" and not _service_ok(f, state):
        return False
    if f.get("needs_email") and not (config.CLIENT_EMAIL_COPY and config.email_transport()):
        return False  # server e-poçt göndərə bilmirsə «sənədi e-poçtla göndərək?» sualı verilmir (boş vəd olmasın)
    when = f.get("when")
    if not when:
        return True
    if "module" in when:
        return has_module(state, when["module"])
    if "field" in when:  # başqa sahənin cavabından asılı (məs. loqo yalnız "loqo var" deyiləndə)
        return option_value(state, when["field"]) in when.get("in", [])
    return True


def applicable_fields(state: TZState, only_asked: bool = True) -> list[str]:
    out = []
    for fid in catalog.flow():
        f = catalog.field(fid)
        if f and field_applicable(fid, state) and (not only_asked or f.get("ask", True)):
            out.append(fid)
    return out


def autofill(state: TZState) -> None:
    """ask:false sahələr şablon dəyəri ilə dolur."""
    for fid, f in catalog.fields().items():
        if f.get("ask", True) is False and fid not in state.fields and f.get("default"):
            set_field(state, fid, f["default"], "template")


# ---------- törəmə tələblər ----------
REQUIREMENT_GROUPS = ("tech", "functional", "security")


def structure_source(state: TZState, source: Source) -> Source:
    if source == "template" and state.structure_confirmed:
        return "confirmed"
    return "standard" if source == "calculated" else source


_TECH_LABELS = {
    "platforma": "platform", "platform": "platform", "платформа": "platform",
    "verilenler bazasi": "database", "database": "database", "база данных": "database",
    "hostinq": "hosting", "hosting": "hosting", "хостинг": "hosting",
}


def explicit_technical_choices(text: str) -> dict[str, str]:
    """Record labelled technology choices without interpreting other answers as preferences."""
    choices = {}
    for line in text.strip().splitlines():
        label, sep, value = line.partition(":")
        key = _TECH_LABELS.get(catalog.fold(label))
        value = value.strip()
        if sep and key and 0 < len(value) <= 200 and "?" not in value:
            choices[key] = value
    return choices


_MODULE_MENTIONS = {
    "banner": ("banner", "banneri", "bannerlər", "slayder", "slayderi", "slider", "баннер", "слайдер"),
    "testimonials": ("müştəri rəyləri", "müştəri reaksiyaları", "customer reviews", "отзывы клиентов"),
    "search": ("axtarış çubuğu", "axtarış xanası", "search bar", "строка поиска"),
    "cart": ("səbət", "shopping cart", "корзина"),
    "newsletter": ("xəbər bülleteni abunəliyi", "newsletter subscription", "подписка на рассылку"),
    "payment": ("onlayn ödəniş", "online payment", "онлайн оплата"),
    "contact_form": ("müraciət forması", "əlaqə forması", "contact form", "форма связи"),
    "user_account": ("istifadəçi hesabı", "şəxsi kabinet", "customer account", "личный кабинет"),
    "blog": ("bloq", "blog", "блог"),
}


def module_source(state: TZState, mod: Module, page: Page | None = None) -> Source:
    if mod.source == "user":
        return "user"
    if mod.type == "multilingual" and (field := state.fields.get("languages")) and field.source == "user":
        return "user"
    aliases = _MODULE_MENTIONS.get(mod.type, ())
    if mod.kind == "standard" and aliases:
        contents = [page.content] if page else [p.content for p in state.structure.pages]
        for content in contents:
            clauses = re.split(r"[.!,;\n]|(?<=\?)", content)
            for clause in clauses:
                folded = catalog.fold(clause)
                if "?" in clause or not folded or is_negative(clause) or any(
                    word in folded.split() for word in ("olmasin", "olmayacaq", "yoxdur", "yox", "optional", "без")
                ):
                    continue
                if any(re.search(rf"(?<!\w){re.escape(catalog.fold(alias))}(?!\w)", folded) for alias in aliases):
                    return "user"
    return structure_source(state, mod.source)


def _requirement_result(entries: dict, platform: str | None = None, why: str = "",
                        platform_variant: str = "") -> dict:
    return {**{group: list(entries[group]) for group in REQUIREMENT_GROUPS}, "entries": entries,
            "platform": platform, "platform_why": why, "platform_variant": platform_variant}


def _add_requirement(bucket: dict, text: str, source: Source, recommendation_id: str = "") -> None:
    weight = {"standard": 1, "template": 0, "confirmed": 2, "user": 3}
    current = bucket.get(text)
    if current is None or weight.get(source, 0) > weight.get(current["source"], 0):
        bucket[text] = {"source": source, "recommendation_id": recommendation_id}


def derive_service(state: TZState, svc: str) -> dict:
    cfg = catalog.service_requirements().get(svc, {})
    canonical = catalog.service_requirements("az").get(svc, {})
    entries = {group: {} for group in REQUIREMENT_GROUPS}
    for group in REQUIREMENT_GROUPS:
        for text, original in zip(cfg.get(group, []), canonical.get(group, [])):
            if isinstance(text, dict):
                _add_requirement(entries[group], text["text"], "template", f"{svc}:{text['id']}")
                continue
            reviewable = group != "security" and svc not in {"email", "support", "payment"}
            key = hashlib.sha256(original.encode("utf-8")).hexdigest()[:16] if reviewable else ""
            _add_requirement(entries[group], text, "template" if reviewable else "standard",
                             f"{svc}:{group}:{key}" if reviewable else "")
    return _requirement_result(entries)


def relocalize(state: TZState, new_lang: str) -> None:
    """Dil dəyişəndə saxlanmış seçim etiketlərini və şablondan gələn səhifə adlarını yeni dilə çevirir."""
    old = state.language
    for fid, fv in state.fields.items():
        fv.value = catalog.relocalize_value(fid, fv.value, new_lang)
    key = structure_key(state)
    if key and old != new_lang:
        a, b = catalog._templates_l(old).get(key), catalog._templates_l(new_lang).get(key)
        if a and b:
            names = {pa["name"]: (pb["name"], pb.get("purpose", "")) for pa, pb in zip(a["pages"], b["pages"])}
            for p in state.structure.pages:
                if p.source == "template" and p.name in names:
                    p.name, p.purpose = names[p.name]
    state.language = new_lang


def derive(state: TZState) -> dict:
    svc = service_of(state)
    if svc not in (None, "website"):
        return derive_service(state, svc)
    base = catalog.base_requirements()
    entries = {group: {} for group in REQUIREMENT_GROUPS}
    for group in REQUIREMENT_GROUPS:
        for item in base[group]:
            if isinstance(item, dict):
                name = item["id"]
                selected = state.technical_choices.get(name)
                if selected:
                    _add_requirement(entries[group], i18n.t(f"chosen_{name}", value=selected), "user")
                else:
                    _add_requirement(entries[group], item["text"], "template", f"website:{name}")
            else:
                source = "user" if group == "functional" and item == base["functional"][0] and option_value(state, "manage_mode") == "self" else "standard"
                _add_requirement(entries[group], item, source)
    page_modules = [(module, page) for page in state.structure.pages for module in page.modules]
    page_modules.extend((module, None) for module in state.structure.global_features)
    for mod, page in page_modules:
        meta = catalog.module(mod.type) if mod.kind == "standard" else None
        if not meta:
            continue
        for group in REQUIREMENT_GROUPS:
            for text in meta.get("effects", {}).get(group, []):
                _add_requirement(entries[group], text, "standard")
        _add_requirement(entries["functional"], i18n.t("module_prefix", title=meta["title"]),
                         module_source(state, mod, page))
    domain = option_value(state, "domain_hosting")
    if domain in ("both", "domain", "hosting", "none"):
        _add_requirement(entries["tech"], i18n.t(f"req_domain_{domain}"), "standard")
    if option_value(state, "existing_site") == "redesign":
        _add_requirement(entries["tech"], i18n.t("req_redesign"), "standard")
    analytics = catalog.analytics_requirements()
    answer = get(state, "seo_analytics")
    option = option_value(state, "seo_analytics")
    if option in analytics:
        for text in analytics[option]:
            _add_requirement(entries["functional"], text, state.fields["seo_analytics"].source)
    elif answer:
        _add_requirement(entries["functional"], i18n.t("req_analytics_custom", value=answer), state.fields["seo_analytics"].source)
    elif "seo_analytics" not in state.skipped:
        for text in analytics.get("default", []):
            _add_requirement(entries["functional"], text, "template", "website:analytics")
    heavy = catalog.heavy_modules()
    if any(m.type in heavy for m in all_modules(state)) or state.custom_items:
        return _requirement_result(entries, i18n.t("platform_laravel"), i18n.t("why_heavy"), "custom")
    return _requirement_result(entries, i18n.t("platform_wp"), i18n.t("why_wp"), "standard")


# ---------- büdcə və vaxt ----------
def estimate(state: TZState) -> dict:
    cfg = catalog.pricing()
    rate = cfg["hourly_rate_azn"]
    module_rows, custom_rows, module_hours = [], [], 0.0
    for p in state.structure.pages:
        for m in p.modules:
            if m.kind == "custom":
                custom_rows.append({"page": p.name, "title": m.description})
                continue
            h = (catalog.module(m.type) or {}).get("hours", 0)
            module_hours += h
            module_rows.append({"page": p.name, "module": catalog.module_title(m.type), "hours": h})
    for m in state.structure.global_features:
        if m.kind == "custom":
            custom_rows.append({"page": i18n.t("page_general"), "title": m.description})
            continue
        h = (catalog.module(m.type) or {}).get("hours", 0)
        module_hours += h
        module_rows.append({"page": i18n.t("page_general"), "module": catalog.module_title(m.type), "hours": h})
    extra_lang = max(0, len(langs(state)) - 1) * cfg["extra_language_hours_per_page"] * len(state.structure.pages)
    fixed = sum(f["hours"] for f in cfg["fixed"])
    subtotal = module_hours + extra_lang + fixed
    overhead = [{"id": o["id"], "label": o["label"], "hours": round(subtotal * o["pct"], 1)} for o in cfg["overhead"]]
    total = round(subtotal + sum(o["hours"] for o in overhead), 1)
    per_day = cfg["hours_per_week"] / 5
    od = {o["id"]: o["hours"] for o in overhead}
    dev_hours = module_hours + extra_lang
    phases = [
        {"phase": i18n.t("phase_design"), "hours": od.get("design", 0)},
        {"phase": i18n.t("phase_dev"), "hours": dev_hours},
        {"phase": i18n.t("phase_qa"), "hours": od.get("qa", 0)},
        {"phase": i18n.t("phase_setup"), "hours": fixed + od.get("pm", 0)},
    ]
    for ph in phases:
        ph["hours"] = round(ph["hours"], 1)
        ph["days"] = max(1, math.ceil(ph["hours"] / per_day)) if ph["hours"] else 0
    weeks = max(1, math.ceil(total / cfg["hours_per_week"]))
    pct = cfg["range_pct"]
    return {
        "hourly_rate_azn": rate,
        "module_rows": module_rows,
        "custom_rows": custom_rows,
        "extra_language_hours": round(extra_lang, 1),
        "fixed_hours": fixed,
        "overhead": overhead,
        "total_hours": total,
        "weeks": weeks,
        "weeks_range": (max(1, math.floor(weeks * (1 - pct))), math.ceil(weeks * (1 + pct))),
        "cost_min": round(total * rate * (1 - pct), -1),
        "cost_max": round(total * rate * (1 + pct), -1),
        "phases": phases,
        "payment_plan": cfg["payment_plan"],
        "has_custom": bool(custom_rows),
    }


# ---------- ziddiyyət yoxlaması ----------
def check_contradictions(state: TZState) -> list[str]:
    warns: list[str] = []
    if not config.SHOW_ESTIMATES or service_of(state) != "website" or not state.structure.pages:
        return warns  # büdcə/müddət ziddiyyəti yalnız hesablama açıq olanda mənalıdır
    est = estimate(state)
    opt = catalog.option_by_label("budget_range", get(state, "budget_range"))
    if opt and opt["value"] is not None and est["cost_min"] > opt["value"]:
        warns.append(i18n.t("warn_budget", lo=int(est["cost_min"]), hi=int(est["cost_max"]), budget=get(state, "budget_range")))
    dl = catalog.option_by_label("deadline", get(state, "deadline"))
    if dl and dl["value"] is not None:
        months_weeks = dl["value"] * 4.3
        if est["weeks_range"][0] > months_weeks:
            warns.append(i18n.t("warn_deadline", deadline=get(state, "deadline"), lo=est["weeks_range"][0], hi=est["weeks_range"][1]))
    if not opt and get(state, "budget_range"):  # sərbəst mətn büdcə ("5000 AZN"): rəqəmi çıxar
        nums = [int(n) for n in re.findall(r"\d+", str(get(state, "budget_range")).replace(" ", ""))]
        if nums and est["cost_min"] > max(nums):
            warns.append(i18n.t("warn_budget_short", lo=int(est["cost_min"]), hi=int(est["cost_max"]), budget=get(state, "budget_range")))
    if len(langs(state)) >= 3 and opt and opt["value"] is not None and opt["value"] <= 1000:
        warns.append(i18n.t("warn_langs"))
    return warns


# ---------- slot məntiqi ----------
def is_skippable(fid: str) -> bool:
    """False: sayt növü, ad, məqsəd kimi məlumatlar olmadan TZ yazmaq olmaz."""
    f = catalog.field(fid) or {}
    return f.get("skippable", True) is not False


def prune_inapplicable(state: TZState) -> list[str]:
    """Cavab dəyişəndən sonra artıq tətbiq olunmayan sahələri silir (məs. «yeni sayt» seçilibsə köhnə saytın linki).
    Silinən sahələrin adlarını qaytarır. Fayllara toxunmur."""
    removed: list[str] = []
    for _ in range(3):  # asılılıq zənciri (məs. brand_assets -> brand_logo) üçün bir neçə keçid
        gone = [fid for fid in list(state.fields) + list(state.skipped)
                if (catalog.field(fid) or {}) and fid != "service" and not field_applicable(fid, state)]
        if not gone:
            break
        for fid in gone:
            state.fields.pop(fid, None)
            if fid in state.skipped:
                state.skipped.remove(fid)
            label = (catalog.field(fid) or {}).get("label", fid)
            if label not in removed:
                removed.append(label)
    return removed


def mark_open(state: TZState, fid: str) -> None:
    """Müştəri bilmir/sonra verəcək: dəyər UYDURULMUR, 'açıq sual' kimi qeyd olunur."""
    state.fields.pop(fid, None)
    if fid not in state.skipped:
        state.skipped.append(fid)


def field_filled(state: TZState, fid: str) -> bool:
    if fid == "service" and "site_type" in state.fields:
        return True  # köhnə sessiyalar və «saytın növü»nü birbaşa deyən müştəri: xidmət veb-saytdır
    return fid in state.fields or fid in state.skipped


def custom_complete(item: CustomItem) -> bool:
    return "details" in item.answers or all(key in item.answers for key in catalog.questions_cfg()["custom_questions"])


def next_slot(state: TZState) -> str:
    """Növbəti sual: əvvəl custom tələblər, sonra axındakı ilk boş sahə/struktur."""
    for item in state.custom_items:
        if not custom_complete(item):
            return f"custom:{item.id}:details"
    for fid in catalog.flow():
        if fid == "structure":
            if uses_structure(state) and not state.structure_confirmed:
                return "structure"
            continue
        if fid == "page_content":  # struktur təsdiqlənəndən sonra hər səhifənin məzmunu
            pid = next_page_pending(state)
            if pid:
                return f"page:{pid}"
            continue
        f = catalog.field(fid)
        if not f or f.get("ask", True) is False or not field_applicable(fid, state):
            continue
        if not field_filled(state, fid):
            return f"field:{fid}"
    return "final"


def next_page_pending(state: TZState) -> Optional[str]:
    """Məzmunu hələ soruşulmamış ilk səhifənin id-si (struktur təsdiqlənməyibsə None)."""
    if not state.structure_confirmed:
        return None
    return next((p.id for p in state.structure.pages if p.content_status == "pending"), None)


def find_page_by_id(state: TZState, pid: str) -> Optional[Page]:
    return next((p for p in state.structure.pages if p.id == pid), None)


def missing_required(state: TZState) -> list[str]:
    miss = []
    for fid in applicable_fields(state):
        f = catalog.field(fid)
        if f.get("required") and not field_filled(state, fid):
            miss.append(f["label"])
    if uses_structure(state) and not state.structure_confirmed:
        miss.append(i18n.t("miss_structure"))
    for c in state.custom_items:
        if not custom_complete(c):
            miss.append(i18n.t("miss_clar", title=c.title))
    return miss