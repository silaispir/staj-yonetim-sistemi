"""Test ve demo için SAHTE staj belgeleri üretir (gerçek kişi verisi içermez).

Hoca derste "kendiniz sahte staj evrakları hazırlayabilirsiniz" dediği için;
doğru doldurulmuş formun yanında kasıtlı hatalı varyantlar (imzasız, kaşesiz,
eski sürüm, yanlış iş günü, taranmış görüntü...) üretilir. Bu varyantlar hem
otomatik testlerde hem de PoC (kavram kanıtı) değerlendirmesinde kullanılır.
"""
from __future__ import annotations

import io
import math
import random
from datetime import date
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from app.services.form_template import (
    FIELDS,
    FORM_CODE_PREFIX,
    FORM_TITLE,
    RECORD_CRITERIA,
    RECORD_FIELDS,
    RECORD_SECTIONS,
    RECORD_SIGNATURE_REGIONS,
    RECORD_TITLE,
    SECTIONS,
    SIGNATURE_REGIONS,
)

_FONT_CANDIDATES = [
    str(Path(__file__).resolve().parent.parent / "assets" / "fonts" / "DejaVuSans.ttf"),  # her ortamda aynı çıktı
    "C:/Windows/Fonts/DejaVuSans.ttf", "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
]
FONT_PATH = next((p for p in _FONT_CANDIDATES if Path(p).exists()), None)
FONT = "TRSans"
if FONT_PATH:
    pdfmetrics.registerFont(TTFont(FONT, FONT_PATH))
else:  # Türkçe karakterler düzgün görünmeyebilir
    FONT = "Helvetica"

SECTION_FIELDS = {
    "ÖĞRENCİ BİLGİLERİ": ["ad_soyad", "ogrenci_no", "tc_no", "telefon", "program", "staj_turu"],
    "İŞYERİ BİLGİLERİ": ["firma_adi", "firma_adres", "firma_telefon", "firma_eposta", "vergi_no", "yetkili", "yetkili_unvan"],
    "STAJ BİLGİLERİ": ["baslangic", "bitis", "is_gunu", "cumartesi", "duzenleme_tarihi"],
}


def make_tc(seed: int) -> str:
    """Algoritmik olarak geçerli SAHTE T.C. kimlik numarası üretir."""
    rnd = random.Random(seed)
    d = [rnd.randint(1, 9)] + [rnd.randint(0, 9) for _ in range(8)]
    d10 = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    d.append(d10)
    d.append(sum(d) % 10)
    return "".join(map(str, d))


# --- imza / kaşe görselleri ----------------------------------------------------------
def signature_png(seed: int) -> bytes:
    rnd = random.Random(seed)
    img = Image.new("RGBA", (360, 140), (255, 255, 255, 0))
    dr = ImageDraw.Draw(img)
    pts = []
    x = 20
    while x < 330:
        pts.append((x, 70 + 35 * math.sin(x / rnd.uniform(12, 25)) * rnd.uniform(0.4, 1)))
        x += rnd.uniform(3, 7)
    dr.line(pts, fill=(20, 40, 120, 255), width=4, joint="curve")
    dr.line([(40, 110), (300, 95)], fill=(20, 40, 120, 255), width=3)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def stamp_png(company: str) -> bytes:
    img = Image.new("RGBA", (320, 320), (255, 255, 255, 0))
    dr = ImageDraw.Draw(img)
    red = (190, 30, 40, 230)
    dr.ellipse((10, 10, 310, 310), outline=red, width=8)
    dr.ellipse((40, 40, 280, 280), outline=red, width=3)
    font = ImageFont.truetype(FONT_PATH, 26) if FONT_PATH else ImageFont.load_default()
    words = company.upper().split()
    lines = [" ".join(words[i:i + 2]) for i in range(0, len(words), 2)][:3]
    for i, ln in enumerate(lines):
        w = dr.textlength(ln, font=font)
        dr.text(((320 - w) / 2, 120 + i * 32), ln, fill=red, font=font)
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


# --- formlar ---------------------------------------------------------------------------
def default_fields(**overrides) -> dict:
    f = {
        "ad_soyad": "Ayşe Yılmaz", "ogrenci_no": "220201001", "tc_no": make_tc(1), "telefon": "0532 111 22 33",
        "program": "Bilgisayar Mühendisliği", "staj_turu": "Staj I",
        "firma_adi": "Örnek Yazılım Teknolojileri A.Ş.", "firma_adres": "Teknokent B Blok No:12 Merkez",
        "firma_telefon": "0312 444 55 66", "firma_eposta": "ik@ornekyazilim.com.tr", "vergi_no": "1234567890",
        "yetkili": "Mert Aksoy", "yetkili_unvan": "Yazılım Geliştirme Müdürü (Bilgisayar Mühendisi)",
        "baslangic": "05.07.2027", "bitis": "30.07.2027", "is_gunu": "20", "cumartesi": "Hayır",
        "duzenleme_tarihi": "01.06.2027",
    }
    f.update(overrides)
    return f


def application_form_pdf(fields: dict, *, signatures=("ogrenci_imza", "firma_imza", "firma_kase"),
                         form_code: str = "STJ-F01 Rev.4", scanned: bool = False, extra_blank_page: bool = False,
                         seed: int = 7) -> bytes:
    """Staj başvuru formu PDF'i. `scanned=True` metin katmanı olmayan taranmış görüntü üretir."""
    if scanned:
        return _scanned(application_form_pdf(fields, signatures=signatures, form_code=form_code, seed=seed))
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFont(FONT, 9)
    c.drawString(40, h - 30, "T.C. ÖRNEK ÜNİVERSİTESİ — MÜHENDİSLİK FAKÜLTESİ")
    c.drawRightString(w - 40, h - 30, f"{FORM_CODE_PREFIX} {form_code}")
    c.setFont(FONT, 15)
    c.drawCentredString(w / 2, h - 62, FORM_TITLE)
    y = h - 95
    for section, keys in SECTION_FIELDS.items():
        c.setFillColorRGB(0.12, 0.23, 0.37)
        c.rect(40, y - 4, w - 80, 16, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1)
        c.setFont(FONT, 10)
        c.drawString(46, y, section)
        c.setFillColorRGB(0, 0, 0)
        y -= 22
        for k in keys:
            c.setFont(FONT, 10)
            c.drawString(50, y, f"{FIELDS[k]}: {fields.get(k, '')}")
            c.setStrokeColorRGB(0.85, 0.85, 0.85)
            c.line(46, y - 5, w - 46, y - 5)
            y -= 19
        y -= 8
    c.setFillColorRGB(0.12, 0.23, 0.37)
    c.rect(40, 190, w - 80, 16, fill=1, stroke=0)
    c.setFillColorRGB(1, 1, 1)
    c.drawString(46, 194, SECTIONS[-1])
    c.setFillColorRGB(0, 0, 0)
    c.setFont(FONT, 8)
    c.drawString(46, 178, "Yukarıdaki bilgilerin doğruluğunu beyan ederim. İşyerimizde staj yapmasını kabul ediyoruz.")
    labels = {"ogrenci_imza": "Öğrenci İmzası", "firma_imza": "İşyeri Yetkilisi İmzası", "firma_kase": "İşyeri Kaşesi"}
    for key, (x0, y0, x1, y1) in SIGNATURE_REGIONS.items():
        c.setStrokeColorRGB(0.6, 0.6, 0.6)
        c.rect(x0, y0, x1 - x0, y1 - y0 - 10, stroke=1, fill=0)
        c.setFont(FONT, 8)
        c.drawCentredString((x0 + x1) / 2, y0 - 10, labels[key])
        if key in signatures:
            png = stamp_png(fields.get("firma_adi", "FİRMA")) if key == "firma_kase" else signature_png(seed + len(key))
            size = 110 if key == "firma_kase" else None
            if size:
                c.drawImage(ImageReader(io.BytesIO(png)), (x0 + x1) / 2 - size / 2, (y0 + y1) / 2 - size / 2 - 5, size, size, mask="auto")
            else:
                c.drawImage(ImageReader(io.BytesIO(png)), x0 + 10, y0 + 15, x1 - x0 - 20, 55, mask="auto")
    c.setFont(FONT, 7)
    c.drawString(40, 30, "Bu belge staj yönetim sistemi demo verisidir; gerçek kişi/kurum bilgisi içermez.")
    c.showPage()
    if extra_blank_page:
        c.setFont(FONT, 10)
        c.drawString(50, h - 60, "(sayfa düzeni bozulmuş — formun devamı)")
        c.showPage()
    c.save()
    return buf.getvalue()


def default_record_fields(**overrides) -> dict:
    """Örnek sicil fişi alanları (varsayılan demo öğrencisi; 05.07–02.08.2027, 20 iş günü)."""
    f = {
        "ad_soyad": "Ayşe Yılmaz", "ogrenci_no": "220201001", "firma_adi": "Örnek Yazılım Teknolojileri A.Ş.",
        "baslangic": "05.07.2027", "bitis": "02.08.2027", "calisilan_gun": "20", "devamsizlik": "0",
        "devam": "95", "ilgi": "90", "bilgi": "85", "ekip": "90", "genel": "90", "sonuc": "Başarılı",
        "yetkili": "Mert Aksoy", "yetkili_unvan": "Yazılım Geliştirme Müdürü (Bilgisayar Mühendisi)",
        "duzenleme_tarihi": "03.08.2027",
    }
    f.update(overrides)
    return f


def record_sheet_pdf(fields: dict, *, signatures=("firma_imza", "firma_kase"), form_code: str = "STJ-F03 Rev.2",
                     scanned: bool = False, seed: int = 11) -> bytes:
    """Staj sicil fişi PDF'i. Gerçek fiş kâğıt olarak gelir; `scanned=True` onun taranmış hâlini benzetir."""
    if scanned:
        return _scanned(record_sheet_pdf(fields, signatures=signatures, form_code=form_code, seed=seed))
    labels = {**RECORD_FIELDS, **RECORD_CRITERIA}
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFont(FONT, 9)
    c.drawString(40, h - 30, "T.C. ÖRNEK ÜNİVERSİTESİ — MÜHENDİSLİK FAKÜLTESİ")
    c.drawRightString(w - 40, h - 30, f"{FORM_CODE_PREFIX} {form_code}")
    c.setFont(FONT, 15)
    c.drawCentredString(w / 2, h - 62, RECORD_TITLE)
    y = h - 95
    for section, keys in RECORD_SECTIONS.items():
        c.setFillColorRGB(0.12, 0.23, 0.37)
        c.rect(40, y - 4, w - 80, 16, fill=1, stroke=0)
        c.setFillColorRGB(1, 1, 1)
        c.setFont(FONT, 10)
        c.drawString(46, y, section)
        c.setFillColorRGB(0, 0, 0)
        y -= 22
        for k in keys:
            c.drawString(50, y, f"{labels[k]}: {fields.get(k, '')}")
            c.setStrokeColorRGB(0.85, 0.85, 0.85)
            c.line(46, y - 5, w - 46, y - 5)
            y -= 19
        y -= 8
    c.setFont(FONT, 8)
    c.drawString(46, y, "Bu fiş işyeri yetkilisince doldurulur ve kapalı zarfla staj komisyonuna teslim edilir; öğrenciye verilmez.")
    names = {"firma_imza": "İşyeri Yetkilisi İmzası", "firma_kase": "İşyeri Kaşesi"}
    for key, (x0, y0, x1, y1) in RECORD_SIGNATURE_REGIONS.items():
        c.setStrokeColorRGB(0.6, 0.6, 0.6)
        c.rect(x0, y0, x1 - x0, y1 - y0 - 10, stroke=1, fill=0)
        c.drawCentredString((x0 + x1) / 2, y0 - 10, names[key])
        if key not in signatures:
            continue
        if key == "firma_kase":
            png = stamp_png(fields.get("firma_adi") or "FİRMA")
            c.drawImage(ImageReader(io.BytesIO(png)), (x0 + x1) / 2 - 55, (y0 + y1) / 2 - 60, 110, 110, mask="auto")
        else:
            c.drawImage(ImageReader(io.BytesIO(signature_png(seed))), x0 + 10, y0 + 15, x1 - x0 - 20, 55, mask="auto")
    c.setFont(FONT, 7)
    c.drawString(40, 30, "Bu belge staj yönetim sistemi demo verisidir; gerçek kişi/kurum bilgisi içermez.")
    c.showPage()
    c.save()
    return buf.getvalue()


def _scanned(pdf_bytes: bytes) -> bytes:
    """PDF'i görüntüye çevirip metin katmanı olmadan yeniden paketler (tarayıcı çıktısı benzetimi)."""
    import pypdfium2 as pdfium

    page = pdfium.PdfDocument(pdf_bytes)[0]
    pil = page.render(scale=1.6).to_pil().convert("L").rotate(0.6, fillcolor=255, expand=False)
    img_buf = io.BytesIO()
    pil.save(img_buf, "JPEG", quality=80)
    out = io.BytesIO()
    c = canvas.Canvas(out, pagesize=A4)
    c.drawImage(ImageReader(io.BytesIO(img_buf.getvalue())), 0, 0, *A4)
    c.showPage()
    c.save()
    return out.getvalue()


def simple_pdf(title: str, lines: list[str]) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    c.setFont(FONT, 14)
    c.drawCentredString(w / 2, h - 60, title)
    c.setFont(FONT, 10)
    y = h - 100
    for ln in lines:
        c.drawString(50, y, ln)
        y -= 16
    c.showPage()
    c.save()
    return buf.getvalue()


def ek2_pdf(name: str, company: str, fee: str = "17.002,00 TL") -> bytes:
    return simple_pdf("EK-2 STAJ ÜCRET BİLDİRİM FORMU", [
        f"Öğrenci: {name}", f"İşyeri: {company}", f"Aylık brüt ücret: {fee}",
        "3308 sayılı Kanun kapsamında işletmece ödenecek ücret bilgisidir.", "", "İşyeri Yetkilisi: (imza)"])


def info_excel(rows: list[dict]) -> bytes:
    from openpyxl import Workbook

    from app.services.form_template import EXCEL_REQUIRED_COLUMNS

    wb = Workbook()
    ws = wb.active
    ws.append(EXCEL_REQUIRED_COLUMNS)
    for r in rows:
        ws.append([r.get(c, "") for c in EXCEL_REQUIRED_COLUMNS])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


LOGBOOK_DAYS = [
    "Şirketin yazılım geliştirme süreçleri, Scrum toplantıları ve kullanılan araçlar hakkında oryantasyon aldım. "
    "Geliştirme ortamımı kurdum; Git, Docker ve Python 3.12 kurulumlarını tamamladım. Ekip liderim proje mimarisini anlattı. "
    "Öğleden sonra kodlama standartlarını ve dal (branch) stratejisini içeren iç dokümanları okudum, sorularımı not ederek mentorumla birlikte gözden geçirdim.",
    "Firmanın müşteri yönetim uygulamasının kaynak kodunu inceledim. FastAPI ile yazılmış REST API katmanını ve PostgreSQL "
    "veritabanı şemasını öğrendim. Mevcut birim testlerini pytest ile çalıştırıp sonuçları raporladım. "
    "Başarısız olan iki testin nedenini araştırdım; tarih alanlarındaki saat dilimi farkından kaynaklandığını bulup ekibe bildirdim.",
    "Bana verilen ilk görev olarak müşteri listesi uç noktasına sayfalama (pagination) özelliği ekledim. Kod incelemesi "
    "sürecinde aldığım geri bildirimlerle sorgu performansını iyileştirdim ve indeks ekledim. "
    "Değişikliğim için birim testleri yazdım, uç noktanın dokümantasyonunu güncelledim ve birleştirme isteğimi (merge request) açtım.",
    "React ile yazılmış yönetim panelinde müşteri arama ekranını geliştirdim. Arama kutusuna gecikmeli istek (debounce) "
    "mantığı ekledim, API ile entegrasyonunu tamamladım ve ekran görüntüleriyle dokümante ettim. "
    "Tasarımcıyla yaptığımız görüşme sonrasında boş sonuç durumu için kullanıcıya gösterilen mesajı yeniden düzenledim.",
    "Docker Compose ile tüm servisleri yerelde ayağa kaldıran yapılandırmayı güncelledim. Jenkins üzerindeki CI hattına "
    "test aşaması ekledim. Haftalık sprint değerlendirme toplantısında yaptığım işleri sundum. "
    "Sunumda aldığım geri bildirimlere göre bir sonraki hafta için görev listemi mentorumla birlikte planladım.",
]


def logbook_pdf(student: str, company: str, start: date, *, copy_page: bool = False, short_page: bool = False) -> bytes:
    from datetime import timedelta

    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4
    for i, text in enumerate(LOGBOOK_DAYS):
        if copy_page and i == 3:
            text = LOGBOOK_DAYS[2]
        if short_page and i == 4:
            text = "Bugün toplantıya katıldım."
        day = start + timedelta(days=i)
        c.setFont(FONT, 11)
        c.drawString(50, h - 50, f"STAJ DEFTERİ — {student} — {company}")
        c.drawString(50, h - 70, f"Tarih: {day:%d.%m.%Y}   Gün: {i + 1}")
        c.setFont(FONT, 10)
        y = h - 110
        words, line = text.split(), ""
        for wd in words:
            if c.stringWidth(line + " " + wd, FONT, 10) > w - 110:
                c.drawString(55, y, line)
                y -= 15
                line = wd
            else:
                line = (line + " " + wd).strip()
        c.drawString(55, y, line)
        c.drawString(55, 90, "Kontrol eden mühendis: Mert Aksoy           İmza: ..........")
        c.showPage()
    c.save()
    return buf.getvalue()


def approval_pdf(student: str, student_no: str, company: str, start: date, end: date) -> bytes:
    return simple_pdf("STAJ KABUL ONAY BELGESİ", [
        f"Öğrenci: {student} ({student_no})", f"İşyeri: {company}",
        f"Staj tarihleri: {start:%d.%m.%Y} – {end:%d.%m.%Y}", "",
        "Yukarıda bilgileri bulunan öğrencinin stajı bölüm staj komisyonunca uygun görülmüştür.", "",
        "Staj Komisyonu Başkanı (imza)"])
