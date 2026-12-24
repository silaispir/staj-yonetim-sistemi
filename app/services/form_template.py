"""Staj başvuru formunun (STJ-F01) şablon tanımı.

Hem örnek belge üreticisi (`scripts/generate_sample_documents.py`) hem de
belge okuyucu aynı tanımı kullanır; böylece form şablonu değiştiğinde tek
yerden güncellenir.
"""
from __future__ import annotations

FORM_TITLE = "STAJ BAŞVURU FORMU"
FORM_CODE_PREFIX = "Form No:"

# alan anahtarı -> formdaki etiket
FIELDS: dict[str, str] = {
    "ad_soyad": "Adı Soyadı",
    "ogrenci_no": "Öğrenci Numarası",
    "tc_no": "T.C. Kimlik No",
    "telefon": "Cep Telefonu",
    "program": "Bölüm / Program",
    "staj_turu": "Staj Türü",
    "firma_adi": "Firma Adı",
    "firma_adres": "Firma Adresi",
    "firma_telefon": "Firma Telefonu",
    "firma_eposta": "Firma E-posta",
    "vergi_no": "Vergi Numarası",
    "yetkili": "Yetkili Adı Soyadı",
    "yetkili_unvan": "Yetkili Unvanı",
    "baslangic": "Staj Başlangıç Tarihi",
    "bitis": "Staj Bitiş Tarihi",
    "is_gunu": "Toplam İş Günü",
    "cumartesi": "Cumartesi Çalışılıyor mu",
    "duzenleme_tarihi": "Form Düzenleme Tarihi",
}

SECTIONS = ["ÖĞRENCİ BİLGİLERİ", "İŞYERİ BİLGİLERİ", "STAJ BİLGİLERİ", "ONAY"]

# İmza/kaşe alanları — PDF koordinatları (nokta, sol-alt köşe orijin): x0, y0, x1, y1
SIGNATURE_REGIONS: dict[str, tuple[float, float, float, float]] = {
    "ogrenci_imza": (50, 70, 200, 170),
    "firma_imza": (215, 70, 365, 170),
    "firma_kase": (380, 60, 550, 180),
}
SIGNATURE_LABELS = {
    "ogrenci_imza": "Öğrenci imzası",
    "firma_imza": "İşyeri yetkilisi imzası",
    "firma_kase": "İşyeri kaşesi",
}

# Öğrenci bilgi Excel dosyasında bulunması gereken sütunlar
EXCEL_REQUIRED_COLUMNS = ["Öğrenci No", "Ad Soyad", "T.C. Kimlik No", "Firma Adı", "Başlangıç", "Bitiş"]


# --- Staj sicil fişi (STJ-F03) ----------------------------------------------------
# İşyeri yetkilisi doldurur; mühürlü zarfla komisyona gelir ve komisyonca taranıp yüklenir.
RECORD_TITLE = "STAJ SİCİL FİŞİ"
RECORD_CODE = "STJ-F03"

RECORD_FIELDS: dict[str, str] = {
    "ad_soyad": "Adı Soyadı",
    "ogrenci_no": "Öğrenci Numarası",
    "firma_adi": "Firma Adı",
    "baslangic": "Staj Başlangıç Tarihi",
    "bitis": "Staj Bitiş Tarihi",
    "calisilan_gun": "Çalışılan İş Günü",
    "devamsizlik": "Devamsızlık (Gün)",
    "sonuc": "Sonuç",
    "yetkili": "Değerlendiren Yetkili",
    "yetkili_unvan": "Yetkili Unvanı",
    "duzenleme_tarihi": "Düzenleme Tarihi",
}

# Değerlendirme ölçütleri (her biri 100 üzerinden puanlanır)
RECORD_CRITERIA: dict[str, str] = {
    "devam": "Devam ve Dakiklik",
    "ilgi": "İşe İlgi ve Sorumluluk",
    "bilgi": "Mesleki Bilgi ve Beceri",
    "ekip": "Ekip Çalışması ve İletişim",
    "genel": "Genel Değerlendirme",
}

RECORD_SECTIONS: dict[str, list[str]] = {
    "ÖĞRENCİ VE İŞYERİ": ["ad_soyad", "ogrenci_no", "firma_adi"],
    "STAJ BİLGİLERİ": ["baslangic", "bitis", "calisilan_gun", "devamsizlik"],
    "DEĞERLENDİRME (100 ÜZERİNDEN)": [*RECORD_CRITERIA, "sonuc"],
    "ONAY": ["yetkili", "yetkili_unvan", "duzenleme_tarihi"],
}

RECORD_SIGNATURE_REGIONS: dict[str, tuple[float, float, float, float]] = {
    "firma_imza": (215, 70, 365, 170),
    "firma_kase": (380, 60, 550, 180),
}
RECORD_SIGNATURE_LABELS = {"firma_imza": "İşyeri yetkilisi imzası", "firma_kase": "İşyeri kaşesi"}
