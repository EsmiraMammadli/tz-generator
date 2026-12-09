"""State-dən yekun TZ sənədini (JSON) qurur. UI paneli, xülasə ekranı, DOCX/PDF və snapshot eyni mənbədən gəlir."""
from __future__ import annotations

from datetime import date
from typing import Any

from . import catalog, config, i18n, rules
from .schemas import RecommendationAnswer, TZState


def sections_titles(service: str | None = None) -> dict[int, str]:
    out = {}
    for n in range(1, 11):
        key = f"sec{n}_{service}"
        out[n] = i18n.t(key if key in i18n.S else f"sec{n}")
    return out


NEEDS_STRUCTURE = {5, 6, 7, 8, 10}


def _item(label: str, value: Any, source: str, req: bool = False, swatches: list[str] | None = None,
          field_id: str | None = None, editable: bool = False, input_type: str | None = None,
          options: list | None = None, page_id: str | None = None, skippable: bool | None = None) -> dict:
    it = {"label": label, "value": value, "source": source, "req": req, "editable": editable}
    if swatches:
        it["swatches"] = swatches  # seçilmiş HEX rənglər: xülasədə və sənəddə rəng nümunəsi kimi göstərilir
    if field_id:
        it["field_id"] = field_id
    if input_type:
        it["input"] = input_type
    if options:
        it["options"] = options
    if page_id:
        it["page_id"] = page_id
    if skippable is not None:
        it["skippable"] = skippable  # false: məcburi sahə, «developer ilə dəqiqləşdirəcəm» göstərilmir
    return it


def _edit_opts(f: dict) -> list[str]:
    return [o["label"] for o in f.get("options", [])]


def _field_items(state: TZState, sec: int) -> list[dict]:
    items = []
    for fid, f in catalog.fields().items():
        if f["section"] != sec:
            continue
        can = f.get("ask", True) is not False and f.get("type") != "file" and fid != "site_type"
        extra = dict(field_id=fid, editable=can, input_type=f.get("type"),
                     options=_edit_opts(f) if f.get("type") in ("choice", "languages") else None,
                     skippable=rules.is_skippable(fid))
        if fid in state.fields:
            fv = state.fields[fid]
            sw = rules.parse_hex_colors(str(fv.value)) if fid == "brand_colors" else None
            source = "standard" if fv.source == "template" and f.get("ask") is False else fv.source
            items.append(_item(f["label"], fv.value, source, swatches=sw, **extra))
        elif fid in state.skipped:
            items.append(_item(f["label"], i18n.t("unspecified"), "open", **extra))
    return items


def page_tree(state: TZState) -> list[dict]:
    out = []
    for p in state.structure.pages:
        out.append({
            "id": p.id, "name": p.name, "sub": False, "kind": p.kind, "purpose": p.purpose, "source": rules.structure_source(state, p.source),
            "content": p.content, "content_status": p.content_status,
            "content_source": "user" if p.content_status == "answered" and p.content else None,
            "modules": [{"type": m.type, "title": (m.description if m.kind == "custom" else catalog.module_title(m.type)),
                         "source": rules.module_source(state, m, p), "custom": m.kind == "custom"} for m in p.modules],
        })
    return out


def _status(state: TZState, sec: int) -> str:
    structured = rules.uses_structure(state)
    if sec == 3 and structured:
        if state.structure_confirmed:
            return "completed"
        return "in_progress" if state.structure.pages else "pending"
    req = [fid for fid in rules.applicable_fields(state) if catalog.field(fid)["section"] == sec]
    if req:
        done = [f for f in req if rules.field_filled(state, f)]
        base = "completed" if len(done) == len(req) else ("in_progress" if done else "pending")
    else:
        base = "completed"
    if structured and sec in NEEDS_STRUCTURE and not state.structure_confirmed:
        base = "in_progress" if (base != "pending" or state.structure.pages) else "pending"
    return base


def _section_source(items: list[dict]) -> str:
    sources = {item["source"] for item in items}
    if not sources:
        return "none"
    return next(iter(sources)) if len(sources) == 1 else "mixed"


def _recommended_item(state: TZState, label: str, value: str, key: str, req: bool = False) -> dict:
    item = _item(label, value, "template", req=req)
    item["recommendation_id"] = key
    decision = state.recommendation_answers.get(key)
    if decision:
        item["recommendation_choice"] = decision.choice
        if decision.choice == "yes":
            item["source"] = "confirmed"
        else:
            item["source"], item["value"] = "user", decision.alternative
    return item


def apply_recommendation_answers(state: TZState, decisions: dict[str, RecommendationAnswer]) -> tuple[list[str], list[str]]:
    if not decisions:
        return [], []
    options = {item["recommendation_id"]: item for section in build_tz(state)["sections"]
               for item in section["items"] if item.get("recommendation_id")}
    updated, rejected = [], []
    for key, answer in decisions.items():
        item = options.get(key)
        if not item or (answer.choice == "no" and not answer.alternative.strip()):
            rejected.append(item["label"] if item else key)
            continue
        if key == "website:analytics":
            value = item["value"].partition(":")[2].strip() if answer.choice == "yes" else answer.alternative.strip()
            rules.set_field(state, "seo_analytics", value, "confirmed" if answer.choice == "yes" else "user")
        else:
            state.recommendation_answers[key] = RecommendationAnswer(
                choice=answer.choice, alternative=answer.alternative.strip() if answer.choice == "no" else "")
        updated.append(item["label"])
    return updated, rejected


def progress(state: TZState) -> int:
    req = rules.applicable_fields(state)  # soruşulan bütün sahələr (loqo/rəng daxil)
    done = sum(1 for f in req if rules.field_filled(state, f))
    pages = state.structure.pages
    structured = rules.uses_structure(state)
    total = len(req) + (1 if structured else 0) + sum(1 for c in state.custom_items) + len(pages)
    cust_done = sum(1 for c in state.custom_items if rules.custom_complete(c))
    done += (1 if (structured and state.structure_confirmed) else 0) + cust_done
    done += sum(1 for p in pages if p.content_status != "pending")
    return int(round(100 * done / total)) if total else 0


def build_tz(state: TZState) -> dict:
    i18n.set_lang(state.language)
    if state.language == "az":
        from .az_text import correct
        state = state.model_copy(deep=True)
        for key, field in state.fields.items():
            if key not in {"company_name", "contact_name", "approver", "domain_name"} and (catalog.field(key) or {}).get("type") == "text" and isinstance(field.value, str):
                field.value = correct(field.value)
        for page in state.structure.pages:
            if page.content:
                page.content = correct(page.content)
    svc = rules.service_of(state)
    SECTIONS = sections_titles(svc)
    # xidmət hələ məlum deyilsə heç bir tövsiyə göstərilmir (boş layihədə «PHP (Laravel)...» çıxmasın)
    d = rules.derive(state) if svc else {"entries": {}, "platform": None}
    est = rules.estimate(state)
    show_est = config.SHOW_ESTIMATES and svc in (None, "website")
    warnings = rules.check_contradictions(state)
    sections: dict[int, list[dict]] = {n: _field_items(state, n) for n in SECTIONS}

    # 2: platforma
    if d["platform"]:
        if selected := state.technical_choices.get("platform"):
            platform = _item(i18n.t("platform_chosen_label"), selected, "user")
        else:
            platform = _recommended_item(state, i18n.t("platform_label"),
                                         f"{d['platform']}. {d['platform_why']}",
                                         f"website:platform:{d['platform_variant']}")
            if platform["source"] != "template":
                platform["label"] = i18n.t("platform_chosen_label")
        sections[2].insert(0, platform)
    # 4: brend bələdçisi (PDF) sahə deyil, yüklənmiş fayldır
    guides = [f.filename for f in state.files if f.kind == "guide"]
    if guides:
        sections[4].append(_item(i18n.t("brand_guide_label"), ", ".join(guides), "user"))
    # 3: səhifə strukturu
    for p in state.structure.pages:
        mods = ", ".join(m.description if m.kind == "custom" else catalog.module_title(m.type) for m in p.modules)
        tag = i18n.t("tag_manual") if any(m.kind == "custom" for m in p.modules) else ""
        mods_txt = i18n.t("modules_line", mods=mods or "—") if (mods or svc in (None, "website")) else ""
        body = ((f"{p.purpose}. " if p.purpose else "") + mods_txt + tag).strip()
        sections[3].append(_item(p.name, body,
                                 "open" if p.content_status == "open" else rules.structure_source(state, p.source),
                                 page_id=p.id, editable=True, input_type="page_content"))
        if p.content_status == "answered" and p.content:
            sections[3].append(_item(i18n.t("page_content_label", name=p.name), p.content, "user",
                                     page_id=p.id, input_type="page_content"))
    for m in state.structure.global_features:
        title = m.description if m.kind == "custom" else catalog.module_title(m.type)
        sections[3].append(_item(i18n.t("global_feature"), title, rules.module_source(state, m)))
    # 5, 6, 7: törəmə tələblər
    rq = i18n.t("req_label")
    for number, group in zip((5, 6, 7), rules.REQUIREMENT_GROUPS):
        for text, meta in d["entries"].get(group, {}).items():
            key = meta["recommendation_id"]
            item = (_recommended_item(state, rq, text, key, req=True) if key
                    else _item(rq, text, meta["source"], req=True))
            sections[number].append(item)
    # 8: çatdırılma (hesablama yalnız SHOW_ESTIMATES=1 olanda; əks halda yalnız müştərinin istədiyi müddət)
    if show_est and state.structure.pages:
        lo, hi = est["weeks_range"]
        sections[8].append(_item(i18n.t("est_duration"), i18n.t("weeks_range", lo=lo, hi=hi) + (i18n.t("custom_not_included") if est["has_custom"] else ""), "calculated"))
        for ph in est["phases"]:
            sections[8].append(_item(ph["phase"], i18n.t("work_days", n=ph["days"]), "calculated"))
        sections[8].append(_item(i18n.t("first_demo"), i18n.t("first_demo_val"), "standard"))
    # 9: əlavələr
    if state.fields.get("brand_assets") and rules.option_value(state, "brand_assets") in ("none", "logo", "colors"):
        sections[9].append(_item(i18n.t("brand_note_label"), i18n.t("brand_note"), "calculated"))
    # 10: büdcə (hesablama yalnız SHOW_ESTIMATES=1 olanda; əks halda yalnız müştərinin dediyi aralıq)
    if show_est and state.structure.pages:
        extra = i18n.t("extra_cost") if est["has_custom"] else ""
        sections[10].append(_item(i18n.t("est_total"), i18n.t("est_total_val", lo=int(est["cost_min"]), hi=int(est["cost_max"]), h=est["total_hours"], extra=extra), "calculated"))
        for pp in est["payment_plan"]:
            sections[10].append(_item(i18n.t("payment_plan_label"), f"{pp['label']}: {pp['pct']}%", "calculated"))

    if svc is None:  # xidmət məlum deyil: şablon defoltları (məs. «Cihaz uyğunluğu») göstərilmir
        for n in sections:
            sections[n] = [i for i in sections[n] if i["source"] not in ("template", "calculated", "standard")]
    out_sections = []
    shown = 0
    for n, title in SECTIONS.items():
        items = sections[n]
        if svc not in (None, "website") and not items:
            continue  # ERP/mobil/email... üçün boş bölmə göstərilmir; nömrələmə ardıcıl qalır
        shown += 1
        disp = n if svc in (None, "website") else shown
        out_sections.append({
            "id": f"s{n}", "number": n, "title": f"{disp}. {title}", "name": title,
            "status": _status(state, n),
            "snippet": _snippet(items),
            "source": _section_source(items),
            "items": items,
        })

    def _clar(c):
        d = c.description.strip()
        head = c.title if not d or catalog.fold(d) == catalog.fold(c.title) else f"{c.title}: {d}"
        details = list(dict.fromkeys(
            value.strip() for value in c.answers.values()
            if value.strip() and value.strip() != i18n.t("unspecified")
        ))
        return " ".join([head + ".", *details, i18n.t("clar_tail")])
    clar = [_clar(c) for c in state.custom_items]
    for fid in state.skipped:
        f = catalog.field(fid)
        if f:
            clar.append(i18n.t("clar_skipped", label=f["label"]))
    for p in state.structure.pages:
        if p.content_status == "open":
            clar.append(i18n.t("clar_page_content", name=p.name))
    missing = rules.missing_required(state)
    return {
        "title": i18n.t("tz_title"),
        "project_name": rules.get(state, "company_name", i18n.t("unnamed")),
        "date": date.today().isoformat(),
        "language": state.language,
        "progress": progress(state),
        "service": svc,
        "service_label": catalog.service_label(svc) if svc else "",
        "estimates": show_est,
        "agency": {"name": config.AGENCY_NAME, "site": config.AGENCY_SITE, "phone": config.AGENCY_PHONE, "email": config.AGENCY_EMAIL},
        "sections": out_sections,
        "page_tree": page_tree(state),
        "files": files_list(state),
        "clarifications": clar,
        "custom_items": [c.model_dump() for c in state.custom_items],
        "warnings": warnings,
        # qiymət/saat/müddət hesablaması yalnız SHOW_ESTIMATES=1 olanda API-yə çıxır
        "budget": est if show_est else {"enabled": False, "module_rows": [], "custom_rows": [], "phases": [], "payment_plan": [],
                                        "overhead": [], "has_custom": False},
        "missing": missing,
        "ready": not missing,
    }


def files_list(state: TZState) -> list[dict]:
    return [{"id": f.id, "kind": f.kind, "filename": f.filename, "ext": f.ext, "size": f.size} for f in state.files]


def _snippet(items: list[dict]) -> str:
    vals = [str(i["value"]) for i in items if not i.get("req")][:2]
    s = "; ".join(vals) if vals else i18n.t("snippet_wait")
    return s if len(s) <= 90 else s[:87] + "…"


def ui_state(state: TZState) -> dict:
    """UI-ın irəliləyiş paneli üçün yığcam state."""
    tz = build_tz(state)
    return {"progress": tz["progress"], "sections": tz["sections"], "page_tree": tz["page_tree"],
            "warnings": tz["warnings"], "ready": tz["ready"], "files": tz["files"],
            "language": state.language, "service": tz["service"], "service_label": tz["service_label"],
            "project_name": tz["project_name"]}
