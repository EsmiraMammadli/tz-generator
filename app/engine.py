"""Söhbət mühərriki (slot-filling). DB-dən və HTTP-dən asılı deyil: TZState + mətn → TurnResult.

Axın: mesaj → (deterministik uyğunlaşdırma | LLM çıxarışı) → state yenilənir → asılılıqlar
→ ziddiyyət yoxlaması → növbəti sual."""
from __future__ import annotations

import difflib
import logging
import re

from . import catalog, config, i18n, rules
from .i18n import set_lang, t
from .llm import Ctx, Extractor, is_confirm, is_default_text, llm_mode
from .schemas import Extraction, Page, PageOp, TurnResult, TZState

log = logging.getLogger("tz.engine")
MAX_RETRIES = 2


# ---------- sual mətnləri ----------
def question_for(slot: str, state: TZState) -> tuple[str, list[str], bool]:
    cfg = catalog.questions_cfg()
    if slot == "final":
        return t("final_q"), [t("chip_summary")], False
    if slot == "structure":
        svc = rules.service_of(state)
        label = rules.get(state, "site_type", "sayt")
        tpl = catalog.template(rules.structure_key(state) or "") or {}
        chips = [t("recommend_yes"), t("recommend_no")]
        for mid in tpl.get("suggest", []):
            if not rules.has_module(state, mid):
                chips.append(t("add_chip", title=catalog.module_title(mid)))
        for sp in tpl.get("suggest_pages", []):
            if not rules.find_page(state, sp["name"]):
                chips.append(t("add_chip_page", title=sp["name"]))
        if state.structure_shown:  # təkrar: qısa sual
            text = t("struct_again")
        else:
            text = t("structure_recommendation", site_type=label) if svc == "website" else t("struct_again")
            state.structure_shown = True
        return text, chips[:4], True
    if slot.startswith("page:"):
        page = rules.find_page_by_id(state, slot.split(":", 1)[1])
        if not page:  # köhnəlmiş slot (səhifə silinib): növbəti real suala keç
            return question_for(rules.next_slot(state), state)
        pc = catalog.service_cfg("page_content_question", rules.service_of(state))
        intro = ""
        if not state.page_intro_shown:
            intro, state.page_intro_shown = (pc.get("intro") or t("page_content_intro")), True
        chips = []
        if sum(1 for p in state.structure.pages if p.content_status == "pending") > 1:
            chips.append(pc["all_later_chip"])  # qalan bütün səhifələr üçün bir kliklə
        question = pc["text"]
        if rules.option_value(state, "site_type") == "ecommerce":
            questions = pc.get("ecommerce_questions", {})
            question = next((questions[m.type] for m in page.modules if m.type in questions), question)
        return intro + question.format(name=page.name), chips, False
    if slot.startswith("custom:"):
        _, cid, qid = slot.split(":")
        item = next(c for c in state.custom_items if c.id == cid)
        if qid == "details":
            return t("custom_details", title=item.title), [t("answer_later")], False
        q = cfg["custom_questions"][qid]
        intro = t("custom_intro", title=item.title) if qid == "who_uses" else ""
        return intro + q, [t("answer_later")], False
    fid = slot.split(":", 1)[1]
    f = catalog.field(fid)
    if fid == "service" and state.turns == 0:  # ilk salamlaşma: forma yox, təbii danışıq üçün nümunə cümlələr
        return f["question"], list(f.get("examples", [])), False
    if fid == "service":
        return f["question"], [o["label"] for o in f["options"]], False
    chips = [o["label"] for o in f.get("options", [])][:8]
    if f.get("skip_chip_label"):  # məs. "Loqonu sonra göndərəcəm"
        chips.append(f["skip_chip_label"])
    elif f.get("default_chip_label"):  # məs. "Nümunə yoxdur": faktiki cavabdır
        chips.append(f["default_chip_label"])
    question = f.get("questions_by_site_type", {}).get(rules.option_value(state, "site_type"), f["question"])
    return question, chips, False


def why_for(slot: str, state: TZState) -> str:
    """Qısa «niyə soruşuruq» izahı: texniki bilməyən müştəri sualın nəyə lazım olduğunu görür."""
    cfg = catalog.questions_cfg()
    if slot == "structure":
        return catalog.service_cfg("structure_question", rules.service_of(state)).get("why", "")
    if slot.startswith("page:"):
        return catalog.service_cfg("page_content_question", rules.service_of(state)).get("why", "")
    if slot.startswith("custom:"):
        return cfg.get("custom_why", "")
    if slot.startswith("field:"):
        return (catalog.field(slot.split(":", 1)[1]) or {}).get("why", "")
    return ""


def widget_for(slot: str) -> str | None:
    """UI-da söhbət daxilində fayl/rəng seçici göstərilən suallar."""
    return {"field:brand_logo": "logo", "field:brand_colors": "colors",
            "field:reference_screenshots": "references"}.get(slot)


def _ack_in_language(ack: str, lang: str) -> bool:
    """LLM bəzən başqa dildə təsdiq cümləsi yazır (ingiliscə söhbətdə «Aydındır!»): belə cümlə atılır."""
    if lang == "en":
        return not re.search(r"[əıöüçşğƏİÖÜÇŞĞа-яА-ЯёЁ]", ack)
    if lang == "ru":
        return bool(re.search(r"[а-яА-ЯёЁ]", ack))
    return not re.search(r"[а-яА-ЯёЁ]", ack)


def _ack(ext: Extraction, state: TZState, fallback: str = "") -> str:
    acks = t("acks")
    own = ext.ack if ext.ack and _ack_in_language(ext.ack, state.language) else ""
    return (own or fallback or acks[state.turns % len(acks)]).strip()


# ---------- başlanğıc ----------
def start(state: TZState) -> TurnResult:
    set_lang(state.language)
    rules.autofill(state)
    state.pending_slot = rules.next_slot(state)
    q, chips, tree = question_for(state.pending_slot, state)
    # service sualı salamlaşmanın özündədir («Başlayaq: hansı layihəni...»): təkrar yazılmır
    reply = t("greeting") if state.pending_slot == "field:service" else t("greeting") + "\n\n" + q
    return TurnResult(reply=reply, chips=chips, show_tree=tree, widget=widget_for(state.pending_slot),
                      why=why_for(state.pending_slot, state))


# ---------- strukturun dəyişdirilməsi ----------
def _structure_contents(state: TZState) -> tuple:
    pages = tuple((page.id, page.name, page.purpose, tuple(m.type for m in page.modules))
                  for page in state.structure.pages)
    return pages, tuple(m.type for m in state.structure.global_features)


def _mark_user_modules(modules: list, types: list[str]) -> list[str]:
    marked = []
    for mod in modules:
        if mod.type in types and mod.source != "user":
            mod.source = "user"
            marked.append(mod.type)
    return marked


def apply_page_ops(state: TZState, ops: list[PageOp], missing: list[str] | None = None) -> list[str]:
    """Səhifə/modul əməliyyatları. Kataloqda olmayan hər şey custom tələbə çevrilir. Qeydlər qaytarır.
    `missing` verilibsə: silinməsi/adı dəyişməsi istənən, amma strukturda tapılmayan səhifələrin adları ora yazılır."""
    set_lang(state.language)
    notes: list[str] = []
    original = _structure_contents(state)
    for op in ops:
        name = op.name.strip()
        if not name:
            continue
        if op.op == "add":
            name = name[:1].upper() + name[1:]  # «bloq» → «Bloq»
        non_web = rules.service_of(state) not in (None, "website")  # ERP/mobil: «səhifə» = modul/ekran, veb kataloqu yoxdur
        mods = [] if non_web else [m for m in op.module_types if catalog.module(m)]
        unknown = [] if non_web else [m for m in op.module_types if not catalog.module(m)]
        if op.op == "add":
            page = rules.find_page(state, name)
            if page and catalog.fold(page.name) == catalog.fold(name):
                if page.source != "user":
                    page.source = "user"
                    notes.append(t("note_page_requested", name=page.name))
                for marked in _mark_user_modules(page.modules, mods):
                    notes.append(t("note_module_requested", title=catalog.module_title(marked)))
                for mid in mods:
                    if not any(mod.type == mid for mod in page.modules):
                        page.modules.append(rules.make_module(mid, "user"))
                        notes.append(t("note_module_added", title=catalog.module_title(mid)))
                continue
            if not mods and not unknown and not non_web:
                mid = catalog.match_module(name)
                mods = [mid] if mid else []
            if mods and not op.purpose and not unknown and all(rules.has_module(state, mid) for mid in mods):
                for marked in _mark_user_modules(list(rules.all_modules(state)), mods):
                    notes.append(t("note_module_requested", title=catalog.module_title(marked)))
                continue
            if page:
                continue  # eyni səhifənin alternativ adı
            if mods == ["newsletter"] and not op.purpose and not unknown:
                if not rules.has_module(state, "newsletter"):
                    state.structure.global_features.append(rules.make_module("newsletter", "user"))
                    notes.append(t("note_module_added", title=catalog.module_title("newsletter")))
                continue
            page = Page(name=name, purpose=op.purpose or "", source="user",
                        modules=[rules.make_module(m, "user") for m in mods])
            state.structure.pages.append(page)
            if not mods and not non_web:
                rules.add_custom(state, name, op.purpose or "", page=name)
            for u in unknown:
                rules.add_custom(state, u, "", page=name)
            page.kind = "custom" if any(m.kind == "custom" for m in page.modules) else "standard"
            notes.append(t("note_page_added", name=name))
        elif op.op == "remove":
            page = rules.find_page(state, name)
            if page:
                titles = {catalog.fold(m.description) for m in page.modules if m.kind == "custom"}
                state.custom_items = [c for c in state.custom_items
                                      if c.page != page.name and catalog.fold(c.title) not in titles]
                state.structure.pages.remove(page)
                notes.append(t("note_page_removed", name=page.name))
            elif missing is not None:
                missing.append(name)
        elif op.op == "rename" and (op.new_name or op.purpose is not None):
            page = rules.find_page(state, name)
            if page:
                old_name = page.name
                new_name = (op.new_name or page.name).strip()[:80] or page.name
                for c in state.custom_items:
                    if c.page == old_name:
                        c.page = new_name
                page.name, page.source = new_name, "user"
                if op.purpose is not None:
                    page.purpose = op.purpose.strip()[:300]
                notes.append(t("note_renamed", old=old_name, new=new_name) if new_name != old_name
                             else t("note_page_edited", name=new_name))
            elif missing is not None:
                missing.append(name)
        elif op.op in ("add_module", "remove_module"):
            page = rules.find_page(state, name)
            holder = page.modules if page else state.structure.global_features
            if op.op == "add_module":
                for m in mods:
                    existing = next((item for item in holder if item.type == m), None)
                    if existing is None:
                        holder.append(rules.make_module(m, "user"))
                        notes.append(t("note_module_added", title=catalog.module_title(m)))
                    elif existing.source != "user":
                        existing.source = "user"
                        notes.append(t("note_module_requested", title=catalog.module_title(m)))
                for u in unknown:
                    rules.add_custom(state, u, "", page=page.name if page else None)
            else:
                before = len(holder)
                holder[:] = [x for x in holder if x.type not in mods]
                if len(holder) != before:
                    notes.append(t("note_module_removed"))
    if original != _structure_contents(state):
        state.structure_confirmed = False
    return notes


# ---------- çıxarışın tətbiqi ----------
def _mark_open(state: TZState, slot: str) -> bool:
    """Müştəri bilmir / sonra verəcək. Dəyər UYDURULMUR: sahə 'açıq sual' kimi TZ-də qeyd olunur."""
    if slot.startswith("page:"):
        page = rules.find_page_by_id(state, slot.split(":", 1)[1])
        if page:
            page.content, page.content_status = "", "open"
            return True
        return False
    if slot.startswith("field:"):
        fid = slot.split(":", 1)[1]
        if rules.is_skippable(fid) or (catalog.field(fid) or {}).get("allow_later"):
            rules.mark_open(state, fid)
            return True
        return False
    if slot.startswith("custom:"):
        _, cid, qid = slot.split(":")
        item = next((item for item in state.custom_items if item.id == cid), None)
        if item is None:
            return False
        item.answers[qid] = t("unspecified")
        return True
    return False


def _apply_site_type(state: TZState, old_value) -> None:
    new_value = rules.structure_key(state)
    if not new_value:
        return
    edited = any(p.source != "template" for p in state.structure.pages)
    if (new_value != old_value and not edited) or not state.structure.pages:
        rules.apply_template(state, new_value)


def _on_service_change(state: TZState, old_service) -> None:
    """Xidmət dəyişəndə (və ya ilk dəfə təyin olunanda): başqa xidmətin sahələri silinir, struktur yenidən qurulur."""
    new_service = rules.service_of(state)
    if new_service == old_service:
        return
    rules.prune_inapplicable(state)
    key = rules.structure_key(state)
    if old_service not in (None, new_service):  # əvvəlki xidmətin strukturu yeni xidmətə aid deyil
        state.structure.pages, state.structure.global_features = [], []
        state.custom_items, state.structure_confirmed, state.structure_shown = [], False, False
        state.recommendation_answers.clear()
        if new_service != "website":
            state.technical_choices.clear()
    if key and not state.structure.pages:
        rules.apply_template(state, key)


def _recover_legacy_page_answers(state: TZState) -> bool:
    """Recover answers saved as '<page> content' custom features by older versions."""
    if not state.page_intro_shown or not state.custom_items:
        return False
    titles = {}
    for page in state.structure.pages:
        for name in (f"{page.name} məzmunu", f"{page.name}nin məzmunu", f"{page.name} content",
                     f"content for {page.name}", f"контент {page.name}"):
            titles[catalog.fold(name)] = page

    merged = set()
    stale_slot = False
    for item in state.custom_items:
        title = catalog.fold(item.title)
        page = titles.get(title)
        if page is None:
            continue
        archived = [item.answers.get("data_input", ""), item.description]
        content = max((v for v in archived if len(v) >= 25 and catalog.fold(v) != title),
                      key=len, default="")
        if not content and page.content_status != "answered":
            continue
        if content and page.content_status != "answered":
            page.content, page.content_status = content, "answered"
        if state.pending_slot == f"page:{page.id}" or (state.pending_slot or "").startswith(f"custom:{item.id}:"):
            stale_slot = True
        merged.add(title)
    if merged:
        state.custom_items[:] = [item for item in state.custom_items if catalog.fold(item.title) not in merged]
        for modules in [state.structure.global_features, *(page.modules for page in state.structure.pages)]:
            modules[:] = [m for m in modules if m.kind != "custom" or catalog.fold(m.description) not in merged]
    return stale_slot


def _page_answers(state: TZState, active: Page, text: str) -> list[tuple[Page, str]]:
    """Accept a single answer or a batch headed by exact page names followed by a colon."""
    pages = {catalog.fold(page.name): page for page in state.structure.pages}
    sections: dict[str, tuple[Page, list[str]]] = {}
    current = None
    for line in text.splitlines():
        label, sep, body = line.partition(":")
        page = pages.get(catalog.fold(label.strip(" #*-"))) if sep else None
        if page is not None:
            _, current = sections.setdefault(page.id, (page, []))
            current.append(body.strip())
        elif current is not None:
            current.append(line)
        elif line.strip():
            return [(active, text)]
    if not sections:
        return [(active, text)]
    return [(page, value) for page, lines in sections.values() if (value := "\n".join(lines).strip())]


def _apply_scoped_answer(state: TZState, slot: str, text: str, ext: Extraction) -> bool:
    if ext.skip_rest and slot.startswith("page:"):
        for page in state.structure.pages:
            if page.content_status == "pending":
                page.content_status = "open"
        return True
    if ext.skip:
        return _mark_open(state, slot)
    if ext.wants_default or not text.strip():
        return False
    if slot.startswith("page:"):
        active = rules.find_page_by_id(state, slot.split(":", 1)[1])
        if active is None or active.content_status != "pending":
            return False
        if active.source == "template" and rules.option_value(state, "site_type") == "ecommerce":
            if catalog.fold(text) in {"yox", "yoxdur", "elave yoxdur", "no", "no additions", "нет", "без дополнений"}:
                active.content_status = "answered"
                return True
        changed = False
        for page, value in _page_answers(state, active, text.strip()):
            if len(value) <= config.MAX_MESSAGE_CHARS:
                page.content, page.content_status = value, "answered"
                changed = True
        if changed and not rules.next_page_pending(state):
            ext.ack = t("page_details_saved")
        elif changed:
            ext.ack = t("page_content_saved")
        return changed

    _, cid, qid = slot.split(":")
    item = next((c for c in state.custom_items if c.id == cid), None)
    if item is None or qid in item.answers or rules.custom_complete(item):
        return False
    item.answers[qid] = text.strip()
    ext.ack = t("custom_details_saved")
    return True


def apply_extraction(state: TZState, slot: str, text: str, ext: Extraction) -> bool:
    # A page description or a feature answer belongs only to its own record.
    if slot.startswith(("page:", "custom:")):
        return _apply_scoped_answer(state, slot, text, ext)
    changed = False
    slot_fid = slot.split(":", 1)[1] if slot.startswith("field:") else None
    order = {fid: i for i, fid in enumerate(catalog.flow())}
    old_service = rules.service_of(state)
    # düzəlişlər: müştəri əvvəlki cavabını dəyişir. Eyni yoxlama qaydaları; yalnız artıq doldurulmuş, soruşulan sahələr
    for fid, raw in ext.corrections.items():
        f = catalog.field(fid)
        if (not f or f.get("ask", True) is False or f.get("type") == "file" or fid == "site_type"
                or fid not in state.fields or not rules.field_applicable(fid, state)):
            continue
        val = rules.coerce_field(fid, raw)
        if val is not None and val != rules.get(state, fid):
            rules.set_field(state, fid, val, "user")
            ext.noted.append(f"{f['label']}: {val}")
            changed = True
    # axın sırası ilə: əvvəlki sahə (məs. domain_hosting) sonrakının (domain_name) tətbiq olunmasını müəyyən edir
    for fid in sorted(ext.fields, key=lambda f: order.get(f, 999)):
        f = catalog.field(fid)
        if not f:
            continue
        extra = fid != slot_fid  # uzun cavabdan çıxarılan, hazırkı sualdan kənar sahə
        if extra and (f.get("ask", True) is False or not rules.field_applicable(fid, state)):
            continue
        if extra and fid in state.fields and state.fields[fid].source == "user":
            continue  # explicit corrections are handled above
        val = rules.coerce_field(fid, ext.fields[fid])
        if val is None:
            continue
        if (extra and fid not in ("service", "site_type") and f.get("type") in ("choice", "languages")
                and not rules.grounded(fid, val, text)):
            continue  # müştəri bunu deməyib («ikiside eyni vaxtda» ≠ «2 raund»): vaxtı gələndə soruşulacaq
        old_val = rules.get(state, fid)
        old_type = rules.option_value(state, "site_type") if fid == "site_type" else None
        rules.set_field(state, fid, val, "user")
        changed = True
        if extra and old_val != val and slot not in ("structure", "final"):
            ext.noted.append(f"{f['label']}: {val}")
        if fid == "site_type":
            _apply_site_type(state, old_type)
    if "service" not in state.fields and "site_type" in state.fields:  # sayt növü deyilib: xidmət veb-saytdır
        opt = next((o for o in catalog.field("service")["options"] if o["value"] == "website"), None)
        if opt:
            rules.set_field(state, "service", opt["label"], "user")
    if rules.service_of(state) != old_service:
        _on_service_change(state, old_service)
        changed = True
        if "site_type" in ext.fields and rules.service_of(state) == "website":
            _apply_site_type(state, None)
    if (slot == "field:service" and rules.service_of(state) not in (None, "website") and "idea" not in state.fields
            and len(text.strip()) >= 20 and not ext.wants_default and "idea" not in ext.fields):
        rules.set_field(state, "idea", text.strip()[:500], "user")  # müştərinin öz sözləri layihə təsviridir
    if ext.skip and slot != "final":
        changed |= _mark_open(state, slot)
    if ext.custom_requests and rules.service_of(state) not in (None, "website"):
        ext.page_ops += [PageOp(op="add", name=c.title.strip()[:80], purpose=c.description[:300])
                         for c in ext.custom_requests if c.title.strip()]
        ext.custom_requests = []
    if ext.page_ops:
        missing: list[str] = []
        notes = apply_page_ops(state, ext.page_ops, missing)
        if missing:  # istənilən səhifə strukturda yoxdur: səssiz keçmə, müştəriyə de
            warn = " ".join(t("note_page_missing", name=m) for m in missing)
            ext.answer = (ext.answer.strip() + "\n" + warn).strip()
            changed = changed or bool(notes)
        if notes:
            changed = True
        elif missing:
            changed = True  # cavab verildi (nəyin tapılmadığı deyiləcək), eyni sual təkrarlanmasın
    for cr in ext.custom_requests:
        if cr.title.strip():
            rules.add_custom(state, cr.title, cr.description, cr.page)
            state.structure_confirmed = False
            changed = True
    if ext.structure_confirmed and state.structure.pages:
        state.structure_confirmed = True
        changed = True
    if slot.startswith("field:"):
        fid = slot.split(":", 1)[1]
        f = catalog.field(fid)
        if (fid not in state.fields and f["type"] in ("person_name", "phone", "email") and text.strip()
                and not ext.wants_default and not ext.skip):  # LLM boş qaytarsa belə düzgün ad/nömrə/e-poçt itməsin
            val = rules.coerce_field(fid, text.strip())
            if val is not None:
                rules.set_field(state, fid, val, "user")
                changed = True
        if (fid not in state.fields and f["type"] == "text" and not ext.wants_default and text.strip()
                and not ext.noted and not ext.skip
                and not any(k != fid for k in ext.fields)):  # «developer ilə dəqiqləşdirəcəm» cavabı dəyər kimi yazılmamalıdır  # LLM başqa sahələri çıxarıbsa bütün mətni bu sahəyə yazma (uydurma olar)
            val = rules.coerce_field(fid, text.strip()[:500])  # sahənin öz yoxlaması (məs. əlaqə məlumatında telefon)
            if val is not None:
                rules.set_field(state, fid, val, "user")  # mətn sahəsində cavab özü dəyərdir
                changed = True
    rules.ensure_requirements(state)
    return changed


def _is_skip_text(txt: str, chip: str) -> bool:
    """«Developer ilə dəqiqləşdirəcəm» düyməsi və ya onun yazı səhvli variantı."""
    if txt == chip:
        return True
    a, b = catalog.fold(txt), catalog.fold(chip)
    return len(a) >= 10 and difflib.SequenceMatcher(None, a, b).ratio() >= 0.86


def _deterministic(state: TZState, slot: str, text: str) -> Extraction | None:
    """Chips və dəqiq uyğunluqlar LLM çağırışı olmadan (kvota qənaəti + uydurmasız)."""
    cfg = catalog.questions_cfg()
    txt = text.strip()
    if catalog.fold(txt) in ("sonra", "later", "позже") and slot.startswith(("field:", "page:", "custom:")):
        return Extraction(skip=True)
    if _is_skip_text(txt, cfg["skip_chip"]) and slot.startswith("field:"):
        return Extraction(skip=True)
    if txt == cfg["custom_default_chip"]:
        return Extraction(wants_default=True)
    if slot.startswith("page:"):
        if _is_skip_text(txt, cfg["skip_chip"]):
            return Extraction(skip=True)
        if txt in (cfg["page_content_question"]["all_later_chip"], catalog.service_cfg("page_content_question", rules.service_of(state))["all_later_chip"]):
            return Extraction(skip_rest=True)
        if rules.is_later(txt):  # «sonra göndərərəm»: məzmun deyil, «sonra» deməkdir
            return Extraction(skip=True, skip_rest=rules.is_later_all(txt))
    if slot == "structure" and txt in (cfg["structure_question"]["chip_ok"], t("recommend_yes")):
        return Extraction(structure_confirmed=True)
    if slot == "structure":
        tpl = catalog.template(rules.structure_key(state) or "") or {}
        for sp in tpl.get("suggest_pages", []):
            if txt == t("add_chip_page", title=sp["name"]):
                return Extraction(page_ops=[PageOp(op="add", name=sp["name"], purpose=sp.get("purpose", ""))])
        for mid in tpl.get("suggest", []):
            if txt == t("add_chip", title=catalog.module_title(mid)):
                return Extraction(page_ops=[PageOp(op="add", name=catalog.module_title(mid), module_types=[mid])])
    if slot == "structure" and is_confirm(txt):  # «qalsın belə», «olar», «yaxşıdır»
        return Extraction(structure_confirmed=True)
    if slot.startswith("field:"):
        fid = slot.split(":", 1)[1]
        f = catalog.field(fid)
        if f.get("default_chip_label") and f.get("default") is not None and rules.is_negative(txt):
            return Extraction(fields={fid: f["default"]})  # «yoxdu» = «Skrinşotum yoxdur» düyməsi ilə eyni
        if rules.is_skippable(fid) and rules.is_later(txt):
            return Extraction(skip=True)
        if f.get("allow_later") and (rules.is_later(txt) or rules.is_negative(txt)):
            return Extraction(skip=True)  # «sonra göndərərəm», «no need»: sonsuz təkrar yox, açıq sual
        if f.get("skip_chip_label") and txt == f["skip_chip_label"]:
            return Extraction(skip=True)
        if f.get("default_chip_label") and txt == f["default_chip_label"]:
            return Extraction(fields={fid: f["default"]})
        if f["type"] in ("choice", "languages") and catalog.option_by_label(fid, txt):
            return Extraction(fields={fid: txt})
    return None


# ---------- əsas növbə ----------
def _finish(state: TZState, ext: Extraction, changed: bool, notes_ack: str = "") -> TurnResult:
    slot = rules.next_slot(state)
    state.pending_slot = slot
    q, chips, tree = question_for(slot, state)
    warns = [w for w in rules.check_contradictions(state) if w not in state.shown_warnings]
    state.shown_warnings += warns
    ack = _ack(ext, state, notes_ack)
    if ext.answer.strip():  # müştərinin sualına bilik bazasından qısa cavab
        ack = ext.answer.strip() + "\n\n" + ack
    if ext.noted:  # bir cavabdan çıxarılan əlavə sahələr: müştəri nəyin qeyd olunduğunu görür və düzəldə bilər
        ack += "\n\n" + t("also_noted", items="; ".join(ext.noted))
    reply = f"{ack}\n\n{q}"
    if warns:
        reply = f"{ack}\n\n⚠️ " + "\n⚠️ ".join(warns) + f"\n\n{q}"
    return TurnResult(reply=reply, chips=chips, show_tree=tree or bool(state.structure.pages and slot == "structure"),
                      ready_for_summary=slot == "final", widget=widget_for(slot), why=why_for(slot, state))


def _reask(state: TZState, slot: str, lead: str) -> TurnResult:
    q, chips, tree = question_for(slot, state)
    return TurnResult(reply=f"{lead}\n\n{q}", chips=chips, show_tree=tree, widget=widget_for(slot),
                      why=why_for(slot, state))


def _handle_unknown(state: TZState, slot: str) -> TurnResult:
    """\"Bilmirəm\" cavabı: təxmin YOXDUR. Əvvəl izah + yenidən sual, ikinci dəfə (və sahə icazə verirsə) açıq sual kimi qeyd."""
    if slot.startswith("custom:"):
        _mark_open(state, slot)
        return _finish(state, Extraction(), True)
    n = state.retries.get(slot, 0) + 1
    state.retries[slot] = n
    if slot.startswith("page:"):
        if n >= 2:
            _mark_open(state, slot)
            return _finish(state, Extraction(ack=t("marked_open")), True)
        return _reask(state, slot, t("dont_guess_page", skip={"az":"Sonra", "ru":"Позже", "en":"Later"}[state.language]))
    if slot.startswith("field:"):
        fid = slot.split(":", 1)[1]
        if rules.is_skippable(fid):
            if n >= 2:
                _mark_open(state, slot)
                return _finish(state, Extraction(ack=t("marked_open")), True)
            return _reask(state, slot, t("dont_guess", skip={"az":"Sonra", "ru":"Позже", "en":"Later"}[state.language]))
        return _reask(state, slot, t("dont_guess_required"))
    return _reask(state, slot, t("dont_guess_structure"))


_Q_MARKERS = ("nədir", "nedir", "nədi ", "nedi ", "ne demek", "nə demək", "nə deməkdir", "ne demekdir", "what is", "what are", "what does", "что такое", "что значит", "что это")


def _invalid_msg(slot: str, text: str = "") -> str:
    """Yanlış tipdə cavab (ad, telefon, e-poçt, əlaqə məlumatı, ünvan): nəyin səhv olduğunu deyən mesaj."""
    if not slot.startswith("field:"):
        return ""
    fid = slot.split(":", 1)[1]
    f = catalog.field(fid) or {}
    if not rules.is_skippable(fid) and rules.is_clarify_text(text):
        return t("contact_required")  # «developer ilə dəqiqləşdirəcəm» məcburi sahədə
    if f.get("invalid"):
        return f["invalid"]
    ftype = f.get("type")
    return t(f"invalid_{ftype}") if ftype in ("person_name", "phone", "email") else ""


def _is_question(text: str) -> bool:
    t_ = text.strip()
    if len(t_) > 160:
        return False
    low = t_.lower()
    return t_.endswith("?") or any(m in low for m in _Q_MARKERS)


def switch_language(state: TZState, lang: str) -> TurnResult:
    """Müştəri dili əl ilə dəyişir: saxlanmış etiketlər çevrilir, cari sual yeni dildə təkrarlanır."""
    if lang in i18n.LANGS and lang != state.language:
        rules.relocalize(state, lang)
    set_lang(state.language)
    slot = state.pending_slot or rules.next_slot(state)
    state.pending_slot = slot
    return _reask(state, slot, t("lang_switched"))


def _second_pass(state: TZState, text: str, extractor: Extractor, ext: Extraction) -> bool:
    """İlk uzun mesajdan xidmət məlum olandan sonra: həmin xidmətin sahələri üçün (dil, platforma, büdcə, auditoriya...) yenidən çıxarış.
    Birinci keçiddə xidmət məlum deyildi və yalnız giriş sahələri çıxarılırdı. Yalnız mətndə əsaslandırılmış, hələ boş sahələr yazılır."""
    try:
        nxt = rules.next_slot(state)
        q_text, _, _ = question_for(nxt, state)
        ext2 = extractor.extract(Ctx(state=state, text=text, slot=nxt, last_question=q_text))
    except Exception:  # noqa: BLE001 - ikinci keçid əlavədir: uğursuzluq söhbəti pozmasın
        log.warning("second_pass_failed")
        return False
    keep = {}
    for fid, raw in ext2.fields.items():
        f = catalog.field(fid) or {}
        if (fid in state.fields or fid in state.skipped or fid in ("service", "site_type", "company_name", "idea", "purpose")
                or f.get("type") not in ("choice", "languages") or not rules.field_applicable(fid, state)):
            continue
        keep[fid] = raw
    if not keep:
        return False
    sub = Extraction(fields=keep)
    changed = apply_extraction(state, "final", text, sub)  # slot «final»: slotun mətn qaydaları işləməsin, hamısı «əlavə» sayılır
    ext.noted += sub.noted
    return changed


def _heuristic_pass(state: TZState, text: str) -> bool:
    """Ilk uzun mesaj: LLM nəyi qaçırıbsa, mətndə AÇIQ yazılanları (dil, auditoriya, müddət, büdcə) qaydalarla tamamlayır. Təxmin yoxdur."""
    try:
        from .llm import HeuristicExtractor
        nxt = rules.next_slot(state)
        probe = Extraction()
        HeuristicExtractor()._extra_fields(Ctx(state=state, text=text, slot=nxt, last_question=""), probe, text, "")
        fields = {fid: v for fid, v in probe.fields.items()
                  if fid in ("languages", "audience", "deadline", "budget_range") and fid not in state.skipped}
        if "budget_range" not in fields and "budget_range" not in state.fields and rules.field_applicable("budget_range", state):
            b = rules.budget_option(text)
            if b:
                fields["budget_range"] = b
        fields = {k: v for k, v in fields.items() if k not in state.fields and rules.field_applicable(k, state)}
        if not fields:
            return False
        sub = Extraction(fields=fields)
        return apply_extraction(state, "final", text, sub)
    except Exception:  # noqa: BLE001 - əlavə keçid söhbəti pozmasın
        log.warning("heuristic_pass_failed")
        return False


def process_turn(state: TZState, text: str, extractor: Extractor) -> TurnResult:
    set_lang(state.language)
    state.turns += 1
    stale_slot = _recover_legacy_page_answers(state)
    if stale_slot:
        return _finish(state, Extraction(ack=t("page_details_saved")), True)
    slot = state.pending_slot or rules.next_slot(state)
    if slot == "structure" and catalog.fold(text) in {"yox", "xeyr", "no", "нет"}:
        return TurnResult(reply=t("structure_alternative"), show_tree=True, why=why_for(slot, state))
    choices = rules.explicit_technical_choices(text)
    if (choices and rules.service_of(state) == "website" and not slot.startswith(("page:", "custom:"))
            and all(rules.explicit_technical_choices(line) for line in text.splitlines() if line.strip())):
        state.technical_choices.update(choices)
        return _finish(state, Extraction(ack=t("technical_choice_saved")), True)
    ext = _deterministic(state, slot, text)
    if ext is None and slot.startswith("page:"):
        target = rules.find_page_by_id(state, slot.split(":", 1)[1])
        if target and _page_answers(state, target, text.strip()) == [(target, text.strip())]:
            normalized = " ".join(text.split())
            duplicate = next((p for p in state.structure.pages
                              if p.id != target.id and p.content_status == "answered"
                              and " ".join(p.content.split()) == normalized), None)
            if duplicate and len(normalized) >= 40:
                return _reask(state, slot, t("page_answer_exists", name=duplicate.name))
    if ext is None and state.turns <= 2:  # dil avtomatik təyini: yalnız söhbətin əvvəlində (ilk 2 sərbəst mesaj)
        lang = i18n.detect_language(text)
        if lang and lang != state.language:
            rules.relocalize(state, lang)
            set_lang(lang)
    if ext is None and slot != "final" and rules.is_greeting(text):  # «salam» cavab deyil: dəyər kimi yazılmır
        return _reask(state, slot, t("greet_back"))
    if ext is None and slot != "final" and _is_question(text):
        expl = catalog.explain(text)
        if expl:  # «ERP nədir?»: izah + eyni sual (cavab kimi qeyd edilmir)
            return _reask(state, slot, expl)
    if ext is None:
        if slot.startswith(("page:", "custom:")):
            ext = Extraction(wants_default=len(text.strip()) <= 80 and is_default_text(text))
        else:
            q_text, _, _ = question_for(slot, state)
            ext = extractor.extract(Ctx(state=state, text=text, slot=slot, last_question=q_text))
    if ext.wants_default and slot != "final" and not (ext.fields or ext.page_ops or ext.custom_requests):
        return _handle_unknown(state, slot)
    first_pass = slot == "field:service" and rules.service_of(state) is None
    changed = apply_extraction(state, slot, text, ext)
    if choices and not slot.startswith(("page:", "custom:")) and rules.service_of(state) == "website":
        state.technical_choices.update(choices)
        changed = True
    if first_pass and rules.service_of(state) and len(text.strip()) >= 50 and llm_mode() == "litellm":
        changed |= _second_pass(state, text, extractor, ext)
    if first_pass and rules.service_of(state) and len(text.strip()) >= 50:
        changed |= _heuristic_pass(state, text)
    if changed and ext.page_ops and not ext.ack:
        ext.ack = t("ack_struct")
    if not changed:
        if slot == "final":
            q, chips, _ = question_for("final", state)
            return TurnResult(reply=t("final_more"), chips=chips, ready_for_summary=True)
        state.retries[slot] = state.retries.get(slot, 0) + 1
        fid = slot.split(":", 1)[1] if slot.startswith("field:") else None
        if state.retries[slot] >= MAX_RETRIES and fid and rules.is_skippable(fid):
            _mark_open(state, slot)  # 2 uğursuz cəhd: dəyər uydurulmur, açıq sual kimi qeyd olunur
            ext.ack = t("marked_open")
        else:
            return _reask(state, slot, _invalid_msg(slot, text) or t("not_understood"))
    return _finish(state, ext, changed)


def after_files(state: TZState, names: list[str]) -> TurnResult:
    """Fayl(lar) yüklənəndən sonra: təsdiq + növbəti sual (məs. loqodan sonra rənglər). Fayl başqa vaxt (📎 menyusu) yüklənibsə eyni sual təkrar verilir."""
    set_lang(state.language)
    rules.ensure_requirements(state)
    return _finish(state, Extraction(ack=t("files_received", names=", ".join(names))), True)


def apply_answers(state: TZState, fields: dict[str, str], page_content: dict[str, str],
                  open_ids: list[str]) -> tuple[list[str], list[str], list[str]]:
    """Xülasədən gələn düzəlişlər: söhbət mətnlərini dəyişmir, yalnız state-i yeniləyir.
    Qaytarır: (yenilənənlər, rədd edilənlər, artıq tətbiq olunmadığına görə silinənlər). Etibarsız dəyər heç vaxt yazılmır."""
    set_lang(state.language)
    notes: list[str] = []
    rejected: list[str] = []

    def label_of(fid: str) -> str:
        return (catalog.field(fid) or {}).get("label", fid)

    for fid in open_ids:
        f = catalog.field(fid)
        if f and rules.is_skippable(fid) and f.get("type") != "file" and rules.field_applicable(fid, state):
            rules.mark_open(state, fid)
            notes.append(f["label"])
        else:
            rejected.append(label_of(fid))
    for fid, raw in fields.items():
        f = catalog.field(fid)
        # sayt növü burada dəyişmir: struktur və səhifə məzmunu ondan asılıdır (söhbətdə dəyişdirilə bilər)
        if (not f or f.get("ask", True) is False or f.get("type") == "file" or fid == "site_type"
                or not rules.field_applicable(fid, state)):
            rejected.append(label_of(fid))
            continue
        if fid in open_ids:
            continue
        val = rules.coerce_field(fid, raw)
        if val is None:
            rejected.append(f["label"])
            continue
        rules.set_field(state, fid, val, "user")
        notes.append(f["label"])
    for pid, text in page_content.items():
        page = rules.find_page_by_id(state, pid)
        if not page:
            rejected.append(pid)
            continue
        val = (text or "").strip()
        if len(val) > config.MAX_MESSAGE_CHARS:
            rejected.append(page.name)
            continue
        if not val:
            page.content, page.content_status = "", "open"
        else:
            page.content, page.content_status = val, "answered"
        notes.append(page.name)
    rules.ensure_requirements(state)
    dropped = rules.prune_inapplicable(state)
    return notes, rejected, dropped


def after_answers(state: TZState, notes: list[str], dropped: list[str], before: str | None = None) -> TurnResult | None:
    """Xülasədəki düzəlişdən sonra: yeni sual açılıbsa (məs. «domen var» seçilib, domen adı lazımdır) onu söhbətə verir,
    əks halda None (xülasədə qalmaq olar)."""
    set_lang(state.language)
    slot = rules.next_slot(state)
    state.pending_slot = slot
    if slot == "final" or slot == before:
        return None  # yeni sual açılmayıb: söhbətdə cari sual olduğu kimi qalır (yan paneldən redaktə də bura düşür)
    return _finish(state, Extraction(ack=t("answers_new_questions")), bool(notes or dropped))


def after_edit(state: TZState, notes: list[str]) -> TurnResult:
    """UI-dakı səhifə ağacı düymələrindən (əlavə/sil/dəyiş) sonra: state-i yenilə və növbəti sualı ver."""
    set_lang(state.language)
    rules.ensure_requirements(state)
    ack = t("after_edit_ok", notes="; ".join(notes)) if notes else t("after_edit_none")
    return _finish(state, Extraction(ack=ack), bool(notes))