"""Staj soru-cevap asistanı.

Akış:
 1. Konu filtresi — staj dışı sorular (İME, ders kaydı...) kibarca reddedilir.
 2. Kişisel sorular ("Başvurum ne durumda?") — öğrencinin kendi başvurusundan yanıtlanır.
 3. Tarih soruları — LLM'e bırakılmaz; akademik takvimden *hesaplanır*.
 4. Sık konular (sigorta, belgeler, defter, cumartesi...) — yönerge maddesi + site içeriğinden
    hazırlanmış, gerekirse kişiselleştirilmiş yanıtlar (chat_intents).
 5. Bilgi tabanı araması — yönerge + site içeriği + komisyonun daha önce verdiği cevaplar.
 6. Yanıt üretimi — seçili sağlayıcı (kural / on-prem LLM / Claude).
 7. Cevap yoksa soru komisyona düşer; komisyon yanıtlayınca öğrenciye bildirim
    gider ve yanıt bilgi tabanına eklenir (aynı soru bir daha sorulduğunda
    sistem kendisi cevaplar). Benzer bekleyen sorular tek seferde yanıtlanabilir.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Question, QuestionStatus, Role, User, utcnow
from app.services import chat_intents, knowledge, notifications
from app.services.ai import call_with_fallback
from app.services.ai.base import AIProvider
from app.services.ai.rule_provider import RuleProvider, confident as _rule_confident
from app.services.calendar import extract_dates, extract_workday_count, fmt, get_calendar
from app.services.textutils import expand, similarity, tokenize, tr_lower

STAJ_TERMS = {tokenize(w)[0] for w in """
staj stajyer stajım stajımı defter sicil fişi sigorta sgk işyeri firma şirket başvuru başvurum
komisyon onay belge evrak form ek-2 ücret maaş iş günü cumartesi pazar yaz tatil zorunlu kabul mühendis
danışman not muafiyet intibak uzatma erteleme yurtdışı erasmus tarih süre dönem kaşe imza ön kontrol
""".split() if tokenize(w)}

# Takvim hesabı gerektiren ama "staj" kelimesi geçmeyen sorular ("6 Temmuz'da başlayabilir miyim?")
START_INTENT = re.compile(r"başla|basla|bitir|biter|bitiş|bitis|olur mu|uygun mu|mümkün mü")
CAN_START = re.compile(r"başlayabilir|baslayabilir|başlasam|başlamam|başlamak|olur mu|uygun mu|mümkün mü")

DATE_INTENT = ("ne zaman", "tarih", "biter", "bitiş", "bitis", "başla", "basla", "hangi gün", "kaç gün",
               "kaç iş günü", "dönem", "tatil", "bayram")

DOC_TERMS = ("defter", "sicil", "fiş", "form", "belge", "evrak", "teslim", "ek-2", "ek 2", "excel", "imza", "kaşe", "not ")

OFF_TOPIC_MSG = ("Bu soru staj soru-cevap sisteminin kapsamı dışındadır. Yalnızca staj ile ilgili "
                 "sorulara yanıt verebiliyorum. Diğer konular için ilgili birime başvurunuz.")
PENDING_MSG = ("Bu soruya bilgi tabanında güvenilir bir cevap bulamadım; uydurmak yerine sorunuzu "
               "staj komisyonuna ilettim. Yanıtlandığında size bildirim gönderilecek.")
AUTO_NOTE = "\n\nℹ️ Bu yanıt otomatik oluşturulmuştur; staj komisyonu tarafından ayrıca kontrol edilecektir."


def _is_staj_related(text: str) -> bool:
    # "staja / stajda / stajı" gibi çekimler 5 harfli kökte "staj"dan ayrışır; doğrudan da bakılır
    return bool(re.search(r"\bstaj", tr_lower(text))) or bool(set(tokenize(expand(text))) & STAJ_TERMS)


def _today() -> date:
    """Testlerde sabitlenebilsin diye ayrı fonksiyon."""
    return date.today()


def _default_year() -> int:
    cal = get_calendar()
    try:
        return int(cal.year_label.split("-")[1])
    except (IndexError, ValueError):
        return date.today().year


def _exam_warnings(cal, start: date, end: date) -> list[str]:
    """Staj dönemi içinde kalan ama bütünleme sınavlarıyla çakışan tarihler için uyarı (Madde 3)."""
    return [f"Bütünleme sınavına girecekseniz dikkat: {p.name} ({fmt(p.start)} – {fmt(p.end)}) staj tarihlerinizle "
            "çakışıyor (Madde 3)." for p in cal.periods if "bütünleme" in tr_lower(p.name) and p.overlaps(start, end)]


def calendar_facts(text: str, today: date | None = None) -> str | None:
    """Soru tarihle ilgiliyse takvimden hesaplanmış, kesin bilgiler üretir."""
    today = today or _today()
    low = tr_lower(text)
    if not any(k in low for k in DATE_INTENT):
        return None
    cal = get_calendar()
    s = get_settings()
    saturday = "cumartesi" in low
    n = extract_workday_count(text) or s.min_internship_workdays
    dates = extract_dates(text, default_year=_default_year())
    lines: list[str] = []
    if len(dates) >= 2:
        start, end = dates[0], dates[1]
        wd = cal.count_workdays(start, end, saturday)
        lines.append(f"{fmt(start)} – {fmt(end)} arası {'cumartesi dahil ' if saturday else ''}{wd} iş günüdür.")
        problems = cal.validate(start, end, saturday)
        lines += [f"Dikkat: {p}" for p in problems] or ["Bu tarih aralığı staj takvimine uygundur."]
        lines += _exam_warnings(cal, start, end)
    elif len(dates) == 1:
        start = dates[0]
        if not cal.is_workday(start, saturday):
            nxt = cal.next_workday(start, saturday)
            lines.append(f"{fmt(start)} iş günü değil; ilk uygun iş günü {fmt(nxt)}.")
            start = nxt
        end = cal.add_workdays(start, n, saturday)
        lines.append(f"{fmt(start)} tarihinde başlayan {n} iş günlük staj {'(cumartesi dahil) ' if saturday else ''}"
                     f"{fmt(end)} tarihinde biter.")
        hol = [h for h in cal.holidays_between(start, end) if not h.half_day]
        if hol:
            lines.append("Aradaki resmî tatiller (iş gününden sayılmaz): " + ", ".join(f"{h.name} ({h.day:%d.%m})" for h in hol) + ".")
        problems = [p for p in cal.validate(start, end, saturday) if "iş günü olmalı" not in p and "Beyan" not in p]
        lines += [f"Dikkat: {p}" for p in problems] or ["Bu tarihler staj takvimine uygundur."]
        lines += _exam_warnings(cal, start, end)
        last = start - timedelta(days=s.min_days_before_start)
        late = today > last
        if late:
            lines.append(f"Dikkat: Bu başlangıç için son başvuru tarihi ({fmt(last)}) geçti; bugün başvurursanız en erken "
                         f"{fmt(cal.next_workday(today + timedelta(days=s.min_days_before_start), saturday))} tarihinde "
                         "başlayabilirsiniz (Madde 6).")
        else:
            lines.append(f"Not: Başvurunuzu staj başlangıcından en az {s.min_days_before_start} gün önce, yani en geç "
                         f"{fmt(last)} tarihine kadar yapmalısınız (Madde 6).")
        if CAN_START.search(low):
            ok = not problems and not late
            exam = _exam_warnings(cal, start, end)
            verdict = (f"Evet, {fmt(start)} tarihinde staja başlayabilirsiniz"
                       + ("; yalnız bütünleme sınavına girecekseniz tarihler çakışıyor." if exam else ".") if ok else
                       f"{fmt(start)} tarihinde başlamak şu hâliyle uygun değil; nedenleri aşağıda.")
            lines.insert(0, verdict)
    else:
        # Tarih verilmemiş ve soru bir belge/teslim süreciyle ilgiliyse ("defteri kaç gün içinde teslim
        # etmeliyim?") staj dönemlerini listelemek yanlış olur; cevap yönergeden aranır.
        if any(k in low for k in DOC_TERMS):
            return None
        lines.append(cal.describe_windows())
        if "bütünleme" in low or "butunleme" in low:
            for p in cal.periods:
                if "bütünleme" in tr_lower(p.name) and p.end >= today:
                    lines.append(f"{p.name}: {fmt(p.start)} – {fmt(p.end)}. Bütünlemeye girecekseniz stajınıza en erken "
                                 f"{fmt(cal.next_workday(p.end + timedelta(days=1), saturday))} tarihinde başlayın; "
                                 "staj tarihleri bütünleme sınavlarıyla çakışmamalıdır (Madde 3).")
        for w in cal.upcoming_windows():
            if cal.count_workdays(w.start, w.end, saturday) >= n:
                first = cal.next_workday(w.start, saturday)
                lines.append(f"{w.name} için en erken başlangıç {fmt(first)}; {n} iş günlük staj "
                             f"{fmt(cal.add_workdays(first, n, saturday))} tarihinde biter.")
    return "\n".join(lines)


def ask(db: Session, user: User | None, text: str, provider: AIProvider) -> Question:
    text = text.strip()[:2000]
    today = _today()
    ctx = chat_intents.Ctx(db=db, user=user, text=text, today=today)
    contexts = knowledge.search(db, text)
    best = contexts[0]["score"] if contexts else 0.0
    cover = contexts[0]["coverage"] if contexts else 0.0
    # Staj terimi yoksa soru; tanınan bir staj konusuysa, içinde başlangıç/bitiş sorulan bir tarih varsa
    # ya da bilgi tabanıyla hem benzer hem büyük ölçüde örtüşüyorsa ilgili sayılır
    # ("İME sınavı ne zaman?" yönergedeki "sınav dönemi" ifadesine benzer ama örtüşmez → konu dışı).
    related = (_is_staj_related(text) or chat_intents.recognizes(ctx)
               or bool(ctx.dates and START_INTENT.search(ctx.low)) or (best >= 0.2 and cover >= 0.5))

    q = Question(student_id=user.id if user else None, text=text, sources=[c["id"] for c in contexts[:3]], confidence=best)

    if not related:
        q.status, q.answer = QuestionStatus.KONU_DISI, OFF_TOPIC_MSG
    else:
        reply = chat_intents.first_match(ctx, chat_intents.PERSONAL)
        facts = None if reply else (calendar_facts(text, today) if ctx.dates else None)
        sss_sure = bool(contexts and contexts[0]["kind"] == "sss" and contexts[0]["score"] >= 0.55)
        if not reply and not facts and not sss_sure:
            reply = chat_intents.first_match(ctx, chat_intents.TOPICAL)
        if not reply and not facts and not sss_sure:
            facts = calendar_facts(text, today)  # tarih verilmemiş dönem soruları ("Ne zaman staj yapabilirim?")
        if reply:
            q.status = QuestionStatus.YZ_YANITLADI
            q.answer = reply.answer.strip() + AUTO_NOTE
            q.sources = chat_intents.article_ids(db, reply.articles) or q.sources
            q.confidence = 1.0
        else:
            # Tarih hesabı ve komisyonun daha önce onayladığı birebir cevaplar modele üretilmez:
            # sayılar ve onaylı ifadeler deterministik kalır, küçük modellerin "ters" yanıt riski ortadan kalkar.
            if facts or (contexts and contexts[0]["kind"] == "sss" and _rule_confident(contexts[0])):
                provider = RuleProvider()
            result, used, _err = call_with_fallback("answer_question", provider, text, contexts, facts)
            # Model "konu dışı" derse yalnızca bilgi tabanında ilgili kayıt yoksa reddedilir;
            # ilgili kayıt varsa karar insana bırakılır (soru komisyona düşer).
            if not result.get("on_topic", True):
                if best < 0.25:
                    q.status, q.answer = QuestionStatus.KONU_DISI, OFF_TOPIC_MSG
                else:
                    q.status, q.answer = QuestionStatus.YANIT_BEKLIYOR, PENDING_MSG
            elif result.get("answerable") and result.get("answer"):
                q.status = QuestionStatus.YZ_YANITLADI
                q.answer = result["answer"].strip() + AUTO_NOTE
                if result.get("used_source_ids"):
                    q.sources = result["used_source_ids"]
            else:
                q.status, q.answer = QuestionStatus.YANIT_BEKLIYOR, PENDING_MSG
    db.add(q)
    db.flush()
    if q.status == QuestionStatus.YANIT_BEKLIYOR:
        for staff in db.scalars(select(User).where(User.role == Role.KOMISYON, User.is_active.is_(True))):
            notifications.notify(db, staff, "Yeni yanıtsız staj sorusu", f"“{text[:200]}”", link="/komisyon/sorular")
    db.commit()
    return q


def similar_pending(db: Session, q: Question, threshold: float = 0.5) -> list[Question]:
    pending = db.scalars(select(Question).where(Question.status == QuestionStatus.YANIT_BEKLIYOR, Question.id != q.id)).all()
    return [p for p in pending if similarity(q.text, p.text) >= threshold]


def staff_answer(db: Session, q: Question, staff: User, answer: str, add_to_kb: bool = True, apply_to_similar: bool = False) -> int:
    targets = [q] + (similar_pending(db, q) if apply_to_similar else [])
    for t in targets:
        t.answer, t.status, t.answered_by_id, t.answered_at = answer, QuestionStatus.YANITLANDI, staff.id, utcnow()
        if t.student:
            notifications.notify(db, t.student, "Sorunuz cevaplanmıştır",
                                 f"“{t.text[:120]}” sorunuz staj komisyonu tarafından yanıtlandı.", link="/sorularim")
    if add_to_kb:
        knowledge.add_faq(db, q.text, answer)
    db.commit()
    return len(targets)


def staff_verify(db: Session, q: Question, staff: User, add_to_kb: bool = True) -> None:
    q.status, q.answered_by_id, q.answered_at = QuestionStatus.DOGRULANDI, staff.id, utcnow()
    if q.student:
        notifications.notify(db, q.student, "Size verilen yanıt doğrudur",
                             f"“{q.text[:120]}” sorunuza sistemin verdiği yanıt komisyon tarafından doğrulandı.", link="/sorularim")
    if add_to_kb and q.answer:
        knowledge.add_faq(db, q.text, q.answer.replace(AUTO_NOTE, ""))
    db.commit()
