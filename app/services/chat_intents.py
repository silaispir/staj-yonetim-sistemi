"""Asistanın sık sorulan konulardaki hazır yanıtları ("niyetler").

Her niyet, öğrencinin kendi kelimeleriyle sorduğu soruyu tanır ve yanıtı yönerge maddesi,
akademik takvim, site içeriği ve — giriş yapmış öğrenci için — kendi başvurusundan
*hesaplayarak* üretir. Sayılar ve tarihler hiçbir zaman modele bırakılmaz.

Yanıt bulunamayan sorular bilgi tabanı aramasına, oradan da komisyona düşer.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Application, AppStatus, KnowledgeItem, User
from app.services.calendar import extract_dates, fmt, get_calendar
from app.services.content import COMMON_MISTAKES, DOCUMENTS, PROCESS_STEPS, SICIL_NOTE
from app.services.textutils import expand, tr_lower

LOGBOOK_DAYS = 30        # Madde 11: staj bitiminden sonra defter teslim süresi
ABROAD_DAYS = 30         # Madde 14: yurt dışı stajlarında başvuru süresi


@dataclass
class Ctx:
    db: Session
    user: User | None
    text: str
    today: date
    low: str = ""        # küçük harfli özgün metin
    wide: str = ""       # eşanlamlılarla genişletilmiş metin
    dates: list[date] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.low = tr_lower(self.text)
        self.wide = tr_lower(expand(self.text))
        self.dates = extract_dates(self.text, default_year=default_year())

    def has(self, pattern: str, wide: bool = False) -> bool:
        return re.search(pattern, self.wide if wide else self.low) is not None

    @property
    def student(self) -> User | None:
        return self.user if self.user and not self.user.is_staff else None

    def application(self) -> Application | None:
        if not self.student:
            return None
        return self.db.scalar(select(Application).where(Application.student_id == self.student.id,
                                                        Application.status != AppStatus.IPTAL)
                              .order_by(Application.created_at.desc()).limit(1))


@dataclass
class Reply:
    intent: str
    answer: str
    articles: list[int] = field(default_factory=list)  # dayanılan yönerge maddeleri


def default_year() -> int:
    try:
        return int(get_calendar().year_label.split("-")[1])
    except (IndexError, ValueError):
        return date.today().year


def article_ids(db: Session, numbers: list[int]) -> list[int]:
    """'Madde N' numaralarını bilgi tabanı kayıt kimliklerine çevirir (kaynak gösterimi için)."""
    ids = []
    for n in numbers:
        it = db.scalar(select(KnowledgeItem.id).where(KnowledgeItem.kind == "yonerge",
                                                      KnowledgeItem.title.like(f"Madde {n} %")))
        if it:
            ids.append(it)
    return ids


def short(d: date) -> str:
    return f"{d:%d.%m.%Y}"


# --- Kişisel: başvurumun durumu ------------------------------------------------------
NEXT_STEP = {
    AppStatus.YZ_DUZELTME: "Aşağıdaki eksikleri giderip başvuru sayfanızdan belgeyi yeniden yükleyin. Tespitin hatalı "
                           "olduğunu düşünüyorsanız gerekçenizi yazarak başvurunuzu komisyona iletebilirsiniz (Madde 8).",
    AppStatus.INCELEMEDE: "Başvurunuz komisyonda inceleniyor. Sonuç size sistemden ve e-posta ile bildirilecek (Madde 8).",
    AppStatus.DUZELTME_ISTENDI: "Komisyonun notuna göre belgenizi düzeltip başvuru sayfanızdan yeniden yükleyin.",
    AppStatus.ONAYLANDI: "Evraklarınız onaylandı. Başvurunuz toplu olarak staj bürosuna iletilecek ve sigorta girişiniz "
                         "yapılacak (Madde 9).",
    AppStatus.STAJ_BUROSUNDA: "Başvurunuz sigorta girişi için staj bürosunda. Staja başlamadan önce e-Devlet'ten SGK işe "
                              "giriş bildirgenizi kontrol edin; sigorta girişi yapılmadan staja başlanamaz (Madde 9).",
    AppStatus.STAJDA: "Stajınız sürüyor. Staj defterinizi her iş günü doldurup her sayfayı mühendise imzalatın (Madde 11).",
    AppStatus.DEFTER_INCELEMEDE: "Staj defteriniz komisyonda inceleniyor (Madde 13).",
    AppStatus.DEFTER_DUZELTME: "Komisyonun uygun bulmadığı defter sayfalarını yeniden düzenleyip yükleyin (Madde 11).",
    AppStatus.STAJ_ONAYLANDI: "Stajınız onaylandı; danışman listesine aktarılacak (Madde 13).",
    AppStatus.AKTARILDI: "Süreç tamamlandı. Notunuzu danışmanınız öğrenci bilgi sistemine girecek (Madde 13).",
}


def my_status(c: Ctx) -> Reply | None:
    personal = (r"başvurum|başvuruma|başvurumu|durumum|ne durumda|onaylandı mı|onaylanmış mı|eksi[kğ]\w*\s*(ne|neler|var)"
                r"|eksiklerim|neden (geri|red|kabul)|niye (geri|red)|ön kontrol sonuc|sonucum|stajım onay")
    if not c.has(personal):
        return None
    if not c.user:
        return Reply("durum", "Başvurunuzun durumunu görebilmem için önce giriş yapmalısınız. Giriş yaptıktan sonra "
                              "'Başvurum ne durumda?' diye sorabilir ya da Başvurularım sayfasına bakabilirsiniz.")
    if c.user.is_staff:
        return Reply("durum", "Bu soru öğrenci hesabına özeldir. Başvuruların durumunu Başvurular sayfasından "
                              "durum filtresiyle görebilirsiniz.")
    app = c.application()
    if not app:
        return Reply("durum", "Sistemde kayıtlı bir başvurunuz görünmüyor. Başvurularım sayfasındaki 'Yeni staj başvurusu' "
                              "ile başvurabilirsiniz; başvuruyu staj başlangıcından en az "
                              f"{get_settings().min_days_before_start} gün önce yapmalısınız (Madde 6).", [6])
    lines = [f"{app.internship_type} başvurunuz ({app.company_name}, {short(app.start_date)} – {short(app.end_date)}, "
             f"{app.workdays} iş günü) şu anda: {app.status.label}.", NEXT_STEP.get(app.status, "")]
    rep = app.ai_report or {}
    if app.status == AppStatus.YZ_DUZELTME and rep.get("results"):
        fails = [r for r in rep["results"] if r["status"] == "kaldi"]
        unknown = [r for r in rep["results"] if r["status"] == "belirsiz"]
        if fails:
            lines.append("Ön kontrolde eksik bulunan maddeler:")
            lines += [f"• {r['title']}: {r['message']}" for r in fails]
        if unknown:
            lines.append("Komisyonun elle kontrol edeceği maddeler: " + ", ".join(r["title"] for r in unknown) + ".")
    if app.status == AppStatus.DUZELTME_ISTENDI and app.commission_note:
        lines.append(f"Komisyonun notu: {app.commission_note}")
    if app.status == AppStatus.DEFTER_DUZELTME and app.logbook_rejected_pages:
        lines.append("Yeniden düzenlenecek sayfalar: " + ", ".join(str(p) for p in app.logbook_rejected_pages) + ".")
    if app.status == AppStatus.STAJDA:
        lines.append(f"Staj bitişiniz {fmt(app.end_date)}; defteri en geç "
                     f"{fmt(app.end_date + timedelta(days=LOGBOOK_DAYS))} tarihine kadar yüklemelisiniz.")
    return Reply("durum", "\n".join(x for x in lines if x), [8])


# --- Başvuru süresi -------------------------------------------------------------------
def apply_deadline(c: Ctx) -> Reply | None:
    if not c.has(r"kaç gün önce|gün önceden|gün öncesinden|ne zamana kadar|son başvuru|en geç ne zaman başvur"
                 r"|ne zaman başvur|başvuru(yu|mu|yu ne)? ne zaman|başvuru süresi|başvuru tarihi|geç mi kaldım|geç kaldım"):
        return None
    if c.has(r"defter|sicil"):  # "Defteri ne zamana kadar yüklemeliyim?" başvuru değil, defter sorusu
        return None
    s = get_settings()
    n = s.min_days_before_start
    abroad = c.has(r"yurt ?dışı|erasmus", wide=True)
    days = ABROAD_DAYS if abroad else n
    lines = [f"Başvurunuzu staj başlangıcından en az {days} gün önce sisteme yüklemelisiniz "
             f"({'Madde 14, yurt dışı stajı' if abroad else 'Madde 6'})."]
    if not abroad:
        lines.append(f"Yurt dışında (Erasmus+ dahil) yapılacak stajlarda bu süre {ABROAD_DAYS} gündür (Madde 14).")
    cal = get_calendar()
    if c.dates:
        start = c.dates[0]
        last = start - timedelta(days=days)
        lines.append(f"{fmt(start)} başlangıcı için son başvuru tarihi: {fmt(last)}.")
        if c.today > last:
            lines.append(f"Bu tarih geçti. Bugün başvurursanız en erken {fmt(cal.next_workday(c.today + timedelta(days=days)))} "
                         "tarihinde başlayabilirsiniz.")
    else:
        app = c.application()
        if app and app.status not in (AppStatus.AKTARILDI, AppStatus.STAJ_ONAYLANDI):
            lines.append(f"Mevcut başvurunuzdaki başlangıç ({fmt(app.start_date)}) için son tarih "
                         f"{fmt(app.start_date - timedelta(days=days))} idi.")
        for w in cal.upcoming_windows(c.today):
            first = cal.next_workday(max(w.start, c.today + timedelta(days=days)))
            if first > w.end:
                continue
            lines.append(f"• {w.name}: en erken {fmt(first)} tarihinde başlayabilirsiniz; bunun için en geç "
                         f"{fmt(first - timedelta(days=days))} tarihine kadar başvurun.")
    return Reply("basvuru_suresi", "\n".join(lines), [6, 14])


# --- Hafta sonu / cumartesi -----------------------------------------------------------
def weekend(c: Ctx) -> Reply | None:
    if not c.has(r"cumartesi|pazar(?!tesi)|hafta ?sonu|haftasonu"):
        return None
    cal = get_calendar()
    s = get_settings()
    n = s.min_internship_workdays
    lines = ["Cumartesi: İşyerinde cumartesi günleri de çalışılıyorsa cumartesiler iş gününe dahil edilebilir. Bunun için "
             "başvuru formunda \"Cumartesi çalışılıyor mu: Evet\" yazmalı ve bunu işyeri yetkilisine onaylatmalısınız; "
             "sistemdeki başvuru formunda da \"İşyerinde cumartesi de çalışılıyor\" kutusunu işaretleyin (Madde 4).",
             "Pazar ve resmî tatiller: Hiçbir durumda iş gününden sayılmaz (Madde 3, Madde 4)."]
    for w in cal.upcoming_windows(c.today):
        if cal.count_workdays(w.start, w.end) >= n:
            start = cal.next_workday(w.start)
            lines.append(f"Örnek: {fmt(start)} başlayan {n} iş günlük staj, cumartesiler sayılırsa "
                         f"{fmt(cal.add_workdays(start, n, True))}, sayılmazsa {fmt(cal.add_workdays(start, n))} tarihinde biter.")
            break
    return Reply("hafta_sonu", "\n".join(lines), [3, 4])


# --- Staj süresi ----------------------------------------------------------------------
def duration(c: Ctx) -> Reply | None:
    if c.dates or not c.has(r"kaç (iş )?gün|kaç hafta|\bsüre(si|sı)?\b|en az|en fazla|en çok|uzunluğ|kaç staj|staj i ve|staj ii"):
        return None
    if c.has(r"önce|defter|sicil|teslim|başvur"):
        return None
    s = get_settings()
    return Reply("sure", (
        f"Mezuniyet için Staj I ve Staj II olmak üzere iki ayrı staj yapmanız gerekir. Her staj en az "
        f"{s.min_internship_workdays} iş günüdür ve tek bir staj {s.max_internship_workdays} iş gününü geçemez (Madde 2).\n"
        "Staj I yazılım geliştirme alanında, Staj II yazılım veya donanım/ağ alanında yapılabilir (Madde 2).\n"
        f"{s.min_internship_workdays} iş günü, arada resmî tatil yoksa ve cumartesi çalışılmıyorsa 4 hafta sürer. "
        "İki stajı aynı yaz arka arkaya da yapabilirsiniz; her biri için ayrı başvuru gerekir."), [2])


# --- Belgeler -------------------------------------------------------------------------
def documents(c: Ctx) -> Reply | None:
    if not c.has(r"hangi (belge|evrak|form)|ne(ler)?\s+yükle|gerekli (belge|evrak)|belgeler|evraklar|evrak|form(u|lar)?[ıi]? nere"
                 r"|nereden indir|indir|şablon|neler gerek|ne gerek"):
        return None
    if c.has(r"defter|sicil|ücret|ek-?2|maaş|para"):
        return None
    lines = ["Staj belgeleri ve kimlerin yükleyeceği (Belgeler sayfasından güncel sürümleri indirebilirsiniz):"]
    lines += [f"• {n} — {w}" for n, w, _ in DOCUMENTS]
    lines.append("Başvuruda yüklenecekler: imzalı ve kaşeli başvuru formu (PDF), öğrenci bilgi Excel dosyası ve ücretli "
                 "stajda Ek-2 ücret bildirim formu. Bunları staj başlangıcından en az "
                 f"{get_settings().min_days_before_start} gün önce yüklemelisiniz (Madde 6).")
    lines.append(f"Staj bitince: staj defteri en geç {LOGBOOK_DAYS} gün içinde PDF olarak yüklenir (Madde 11).")
    lines.append(SICIL_NOTE + " (Madde 12)")
    return Reply("belgeler", "\n".join(lines), [6, 11, 12])


# --- Ücret / Ek-2 ---------------------------------------------------------------------
def payment(c: Ctx) -> Reply | None:
    if not c.has(r"ücret|ek-?2|ek 2", wide=True):
        return None
    return Reply("ucret", (
        "İşletmeler 3308 sayılı Kanun kapsamında stajyere ücret ödeyebilir; ancak ücret ödenmesi stajın kabulü için "
        "zorunlu değildir (Madde 10).\n"
        "Ücret alacaksanız Ek-2 ücret bildirim formunu doldurup başvurunuza eklemelisiniz; sistemdeki başvuru formunda "
        "\"Stajdan ücret alacağım\" kutusunu işaretleyin. Ek-2 eksikse ön kontrol başvuruyu geri gönderir.\n"
        "Ücret almıyorsanız Ek-2 formunu yüklemezsiniz (Madde 6). Ek-2 boş formu Belgeler sayfasındadır."), [6, 10])


# --- Sigorta --------------------------------------------------------------------------
def insurance(c: Ctx) -> Reply | None:
    if not c.has(r"sigorta", wide=True):
        return None
    lines = ["Stajyer öğrencilerin iş kazası ve meslek hastalığı sigortası 5510 sayılı Kanun gereğince üniversite "
             "tarafından yapılır; sizin ya da işyerinin ayrıca sigorta yaptırmanız gerekmez (Madde 9).",
             "Süreç: Komisyon başvurunuzu onaylar → onaylanan başvurular toplu olarak fakülte staj bürosuna iletilir → "
             "staj bürosu SGK işe giriş bildirgesini verir.",
             "Staja başlamadan önce e-Devlet'te \"SGK Tescil ve Hizmet Dökümü\" veya \"İşe Giriş Bildirgesi\" ekranından "
             "girişinizi kontrol edin. Sigorta girişi yapılmadan staja başlanamaz (Madde 9).",
             "Yurt dışı stajlarında sigorta, ilgili programın kurallarına göre yürütülür (Madde 14)."]
    app = c.application()
    if app:
        if app.status in (AppStatus.YZ_DUZELTME, AppStatus.INCELEMEDE, AppStatus.DUZELTME_ISTENDI):
            lines.append(f"Sizin başvurunuz henüz onaylanmadığı için ({app.status.label}) sigorta girişi yapılmadı.")
        elif app.status == AppStatus.ONAYLANDI:
            lines.append("Sizin başvurunuz onaylandı; staj bürosuna gönderilmeyi bekliyor.")
        elif app.status == AppStatus.STAJ_BUROSUNDA:
            lines.append("Sizin başvurunuz staj bürosuna gönderildi; sigorta girişinizi e-Devlet'ten kontrol edebilirsiniz.")
    return Reply("sigorta", "\n".join(lines), [9, 14])


# --- Staj defteri ---------------------------------------------------------------------
def logbook(c: Ctx) -> Reply | None:
    if not c.has(r"defter"):
        return None
    lines = ["Staj defterine her iş günü yaptığınız çalışmaları yazıp her sayfayı kontrol eden mühendise imzalatırsınız "
             "(Madde 11). Defter bilgisayarda veya elle doldurulabilir; şablonu Belgeler sayfasındadır.",
             f"Staj bitiminden sonra en geç {LOGBOOK_DAYS} gün içinde defteri tarayıp PDF olarak sisteme yüklemelisiniz. "
             "Komisyon uygun bulmadığı sayfaların yeniden düzenlenmesini isteyebilir (Madde 11).",
             "Komisyon, defter ve sicil fişini değerlendirerek stajı kabul eder veya reddeder (Madde 13)."]
    app = c.application()
    if app:
        lines.append(f"Sizin stajınız {fmt(app.end_date)} tarihinde bitiyor; defteri en geç "
                     f"{fmt(app.end_date + timedelta(days=LOGBOOK_DAYS))} tarihine kadar yüklemelisiniz.")
    return Reply("defter", "\n".join(lines), [11, 13])


# --- Form ve ön kontrol ---------------------------------------------------------------
def form_rules(c: Ctx) -> Reply | None:
    if not c.has(r"ön kontrol|28 madde|neler kontrol|ne kontrol|nelere dikkat|neye dikkat|formu? (nasıl )?doldur"
                 r"|kaşe|imza|reddedil|geri gönder|neden red|form sürüm|eski form"):
        return None
    from app.services.document_checks import CHECKS
    crit = [ch.title for ch in CHECKS if ch.severity == "kritik"]
    lines = ["Başvuru formu bilgisayarda doldurulmalı, sayfa düzeni bozulmamalı ve tek sayfa olmalıdır. Formda öğrenci "
             "imzası, işyeri yetkilisinin imzası ve işyeri kaşesi bulunmalı; T.C. kimlik no, telefon, tarih ve iş günü "
             "bilgileri eksiksiz ve doğru yazılmalıdır (Madde 7). Eski form sürümleri kabul edilmez (Madde 6).",
             f"Sistem yüklediğiniz belgeyi {len(CHECKS)} maddeye göre otomatik kontrol eder. Kritik maddelerden biri eksikse "
             "başvuru size geri gönderilir:",
             "• " + "\n• ".join(crit),
             "Sık yapılan hatalar: " + " ".join(COMMON_MISTAKES),
             "Ön kontrolün hatalı olduğunu düşünüyorsanız başvuru sayfanızdan gerekçenizi yazarak başvurunuzu komisyona "
             "iletebilirsiniz (Madde 8)."]
    return Reply("form", "\n".join(lines), [6, 7, 8])


# --- Süreç ----------------------------------------------------------------------------
def process(c: Ctx) -> Reply | None:
    if not c.has(r"süre[çc]|adım|aşama|nasıl başvur|başvuru nasıl|nereden başla|ne yapma(m|lıyım)|sonra ne|ilk ne"):
        return None
    lines = ["Staj süreci adım adım:"]
    lines += [f"{i}. {t}: {d}" for i, (_, t, d) in enumerate(PROCESS_STEPS, 1)]
    return Reply("surec", "\n".join(lines), [6, 8, 9, 11, 13])


# --- Not / değerlendirme --------------------------------------------------------------
def grading(c: Ctx) -> Reply | None:
    if not c.has(r"\bnot(um|umu|u|lar|larım)?\b|\bobs\b|danışman|değerlendir|kabul edilmez|reddedilirse|onaylan(ınca|dıktan|ırsa)|harf notu"):
        return None
    if c.has(r"defter|sigorta|ön kontrol|form|teknisyen|mühendis|staj ?yer|işyer|firma|şirket"):
        return None
    return Reply("not", (
        "Staj komisyonu staj defterinizi ve işyerinden gelen sicil fişini değerlendirerek stajınızı kabul eder veya "
        "reddeder. Eksik gün sayısı olan stajlar, eksik günler tamamlanana kadar kabul edilmez (Madde 13).\n"
        "Kabul edilen stajlar danışman listesine aktarılır ve notunuzu danışmanınız öğrenci bilgi sistemine (OBS) "
        "girer (Madde 13). Sürecin bu adımını Başvurularım sayfasındaki \"Staj sürecim\" listesinden izleyebilirsiniz."), [12, 13])


# --- İşyeri koşulları -----------------------------------------------------------------
def workplace(c: Ctx) -> Reply | None:
    relative = c.has(r"\b(annem|babam|kardeşim|ablam|abim|eşim|amcam|dayım|teyzem|halam|akraba|ailem|yakın(ım|larım))\w*")
    engineer = c.has(r"mühendis\w*\s+(şart|gerek|zorunlu|olmalı|olması|lazım)|mühendis (olan|bulunan)|kimin gözetim")
    if not (relative or engineer):
        return None
    lines = ["Staj, bünyesinde en az bir bilgisayar mühendisi veya ilgili alanda lisans mezunu mühendis çalışan kamu "
             "kurum ve kuruluşlarında ya da özel işletmelerde yapılır; stajınız boyunca bu mühendisin gözetiminde "
             "çalışırsınız (Madde 5)."]
    if relative:
        lines.append("Birinci derece yakınlarınıza (anne, baba, kardeş, eş) ait işyerlerinde staj yapılması komisyon "
                     "onayına tabidir; başvurunuzda bu durumu belirtin, komisyon değerlendirir (Madde 5).")
    else:
        lines.append("Mühendisin bilgisayar mühendisi olması şart değildir; yazılım, elektrik-elektronik gibi ilgili "
                     "mühendislik alanları komisyonca kabul edilebilir. Emin değilseniz başvurudan önce komisyona danışın.")
    return Reply("isyeri", "\n".join(lines), [5])


# --- Muafiyet / intibak ---------------------------------------------------------------
def exemption(c: Ctx) -> Reply | None:
    if not c.has(r"muaf|intibak|yatay geçiş|dikey geçiş|önceki (okul|üniversite|bölüm)|sigortalı çalış|ay çalıştım|yıl çalıştım"):
        return None
    return Reply("muafiyet", (
        "Yatay veya dikey geçişle geldiyseniz önceki kurumunuzda yaptığınız stajlar, belgelendirmeniz hâlinde komisyon "
        "kararıyla kabul edilebilir (Madde 15).\n"
        "Bir işyerinde en az 6 ay sigortalı çalıştığınızı belgelerseniz (ör. e-Devlet SGK hizmet dökümü) komisyon staj "
        "muafiyeti değerlendirmesi yapar; muafiyet kendiliğinden verilmez (Madde 15)."), [15])


# --- Selamlaşma -----------------------------------------------------------------------
def greeting(c: Ctx) -> Reply | None:
    words = re.findall(r"\w+", c.low)
    if len(words) > 5 or not c.has(r"^(merhaba|selam|selamlar|iyi günler|günaydın|iyi akşamlar|hey|teşekkür|sağ ?ol|eyvallah)"):
        return None
    if c.has(r"teşekkür|sağ ?ol|eyvallah"):
        return Reply("selam", "Rica ederim. Staj ile ilgili başka bir sorunuz olursa buradayım.")
    name = f" {c.user.full_name.split()[0]}" if c.user and not c.user.is_staff else ""
    return Reply("selam", (
        f"Merhaba{name}! Staj yönergesine, akademik takvime ve sistemdeki belgelere göre yanıt veriyorum. Örneğin:\n"
        "• \"6 Temmuz'da başlayabilir miyim?\"\n• \"Kaç gün önce başvurmalıyım?\"\n• \"Hangi belgeler gerekli?\"\n"
        "• \"Sigortamı kim yapar?\"\n• \"Başvurum ne durumda?\""))


# Sıra önemlidir: kişisel ve daha özel niyetler önce gelir.
PERSONAL: list[Callable[[Ctx], Reply | None]] = [greeting, my_status, apply_deadline]
TOPICAL: list[Callable[[Ctx], Reply | None]] = [logbook, weekend, payment, insurance, workplace, exemption, form_rules,
                                                documents, process, duration, grading]


def first_match(c: Ctx, handlers: list[Callable[[Ctx], Reply | None]]) -> Reply | None:
    for h in handlers:
        r = h(c)
        if r:
            return r
    return None


def recognizes(c: Ctx) -> bool:
    """Soru tanınan bir staj konusuna mı ait? (konu dışı filtresi için)"""
    return first_match(c, PERSONAL + TOPICAL) is not None
