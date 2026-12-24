"""Boş form şablonlarını ve PoC (kavram kanıtı) için sahte test belgelerini üretir.

Kullanım:
    python scripts/generate_sample_documents.py

Çıktılar:
    app/static/forms/   -> öğrencilerin indireceği boş formlar ve şablonlar
    samples/            -> ön kontrolü denemek için doğru ve kasıtlı hatalı belgeler
    app/static/icons/   -> PWA simgeleri
"""
from __future__ import annotations

import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402

from app.services import sample_docs as sd  # noqa: E402
from app.services.form_template import FIELDS  # noqa: E402

FORMS = ROOT / "app" / "static" / "forms"
SAMPLES = ROOT / "samples"
ICONS = ROOT / "app" / "static" / "icons"

VARIANTS = {
    "01_dogru_form.pdf": ({}, {}),
    "02_kasesiz.pdf": ({}, {"signatures": ("ogrenci_imza", "firma_imza")}),
    "03_ogrenci_imzasi_yok.pdf": ({}, {"signatures": ("firma_imza", "firma_kase")}),
    "04_eski_form_surumu.pdf": ({}, {"form_code": "STJ-F01 Rev.2"}),
    "05_yanlis_is_gunu.pdf": ({"is_gunu": "21"}, {}),
    "06_gecersiz_tc.pdf": ({"tc_no": "12345678901"}, {}),
    "07_sayfa_duzeni_bozuk.pdf": ({}, {"extra_blank_page": True}),
    "08_taranmis_goruntu.pdf": ({}, {"scanned": True}),
    "09_eksik_firma_bilgisi.pdf": ({"firma_adres": "", "vergi_no": ""}, {}),
}


RECORD_VARIANTS = {
    "sicil_fisi_dogru.pdf": ({}, {}),
    "sicil_fisi_kasesiz.pdf": ({}, {"signatures": ("firma_imza",)}),
    "sicil_fisi_eksik_gun.pdf": ({"calisilan_gun": "17", "devamsizlik": "3"}, {}),
    "sicil_fisi_puan_eksik.pdf": ({"bilgi": "", "sonuc": ""}, {}),
    "sicil_fisi_taranmis.pdf": ({}, {"scanned": True}),
}


def main() -> None:
    FORMS.mkdir(parents=True, exist_ok=True)
    SAMPLES.mkdir(parents=True, exist_ok=True)
    ICONS.mkdir(parents=True, exist_ok=True)

    blank = {k: "" for k in FIELDS}
    (FORMS / "staj_basvuru_formu_bos.pdf").write_bytes(sd.application_form_pdf(blank, signatures=()))
    (FORMS / "ek2_ucret_formu_bos.pdf").write_bytes(sd.ek2_pdf("....................", "....................", "..........."))
    (FORMS / "ogrenci_bilgi_sablonu.xlsx").write_bytes(sd.info_excel([]))
    (FORMS / "staj_defteri_sablonu.pdf").write_bytes(sd.simple_pdf("STAJ DEFTERİ SAYFASI", [
        "Tarih: ....../....../20....      Gün: ......", "", "Yapılan çalışmalar:", *["." * 110] * 20, "",
        "Kontrol eden mühendis: ............................   İmza: ..........."]))

    base = sd.default_fields(bitis="02.08.2027")
    for name, (field_over, kwargs) in VARIANTS.items():
        (SAMPLES / name).write_bytes(sd.application_form_pdf({**base, **field_over}, **kwargs))
    (SAMPLES / "ogrenci_bilgi.xlsx").write_bytes(sd.info_excel([{
        "Öğrenci No": base["ogrenci_no"], "Ad Soyad": base["ad_soyad"], "T.C. Kimlik No": base["tc_no"],
        "Firma Adı": base["firma_adi"], "Başlangıç": base["baslangic"], "Bitiş": base["bitis"]}]))
    (SAMPLES / "ek2_ucret_formu.pdf").write_bytes(sd.ek2_pdf(base["ad_soyad"], base["firma_adi"]))
    (SAMPLES / "staj_defteri_dogru.pdf").write_bytes(sd.logbook_pdf(base["ad_soyad"], base["firma_adi"], date(2026, 7, 6)))
    (SAMPLES / "staj_defteri_kopya_sayfali.pdf").write_bytes(
        sd.logbook_pdf(base["ad_soyad"], base["firma_adi"], date(2026, 7, 6), copy_page=True, short_page=True))
    # Sicil fişleri: gerçekte kâğıt gelir ve komisyonca taranır; dijital olanlar kural tabanlı kontrolü dener
    for name, (field_over, kwargs) in RECORD_VARIANTS.items():
        (SAMPLES / name).write_bytes(sd.record_sheet_pdf(sd.default_record_fields(**field_over), **kwargs))
    (SAMPLES / "BILGI.txt").write_text(
        "Bu klasördeki tüm belgeler SAHTEDİR (demo/test amaçlı).\n"
        f"Demo öğrenci: {base['ad_soyad']} / {base['ogrenci_no']} / T.C. {base['tc_no']}\n"
        f"Firma: {base['firma_adi']}\nTarihler: {base['baslangic']} - {base['bitis']} (20 iş günü, 15 Temmuz tatil)\n",
        encoding="utf-8")

    for size in (192, 512):
        img = Image.new("RGB", (size, size), (22, 48, 79))
        dr = ImageDraw.Draw(img)
        font = ImageFont.truetype(sd.FONT_PATH, int(size * 0.62)) if sd.FONT_PATH else ImageFont.load_default()
        w = dr.textlength("S", font=font)
        dr.text(((size - w) / 2, size * 0.12), "S", fill=(255, 255, 255), font=font)
        img.save(ICONS / f"icon-{size}.png")
    print(f"Formlar: {FORMS}\nÖrnekler: {SAMPLES}\nSimgeler: {ICONS}")


if __name__ == "__main__":
    main()
