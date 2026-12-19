"""Ön kontrol: doğru form geçmeli, her kasıtlı hata kendi maddesinde yakalanmalı (PoC doğrulaması)."""
from datetime import date

import pytest

from app.services import sample_docs as sd
from app.services.document_checks import CHECKS, run_checks, valid_tc
from app.services.textutils import mask_pii

FIELDS = sd.default_fields(bitis="02.08.2027")
FORM = {"full_name": FIELDS["ad_soyad"], "student_no": FIELDS["ogrenci_no"], "tc_no": FIELDS["tc_no"],
        "company_name": FIELDS["firma_adi"], "start_date": date(2027, 7, 5), "end_date": date(2027, 8, 2),
        "saturday_included": False, "paid": False}
EXCEL = sd.info_excel([{"Öğrenci No": "1", "Ad Soyad": "x", "T.C. Kimlik No": "1", "Firma Adı": "x", "Başlangıç": "x", "Bitiş": "x"}])
SUBMITTED = date(2027, 6, 1)


def _failed(report):
    return {r["id"] for r in report["results"] if r["status"] == "kaldi"}


def test_kontrol_listesi_en_az_24_madde():
    assert len(CHECKS) >= 24
    assert len({c.id for c in CHECKS}) == len(CHECKS)


def test_dogru_form_tum_kontrollerden_gecer():
    r = run_checks(FORM, sd.application_form_pdf(FIELDS), excel_bytes=EXCEL, submitted_on=SUBMITTED)
    assert r["decision"] == "inceleme"
    assert r["summary"] == {"gecti": len(CHECKS), "kaldi": 0, "belirsiz": 0}


@pytest.mark.parametrize("fields, kwargs, expected", [
    ({}, {"signatures": ("ogrenci_imza", "firma_imza")}, {"firma_kase"}),
    ({}, {"signatures": ("firma_imza", "firma_kase")}, {"ogrenci_imza"}),
    ({}, {"form_code": "STJ-F01 Rev.2"}, {"form_surumu"}),
    ({"is_gunu": "21"}, {}, {"is_gunu"}),
    ({"tc_no": "12345678901"}, {}, {"tc_gecerli", "tc_ayni"}),
    ({}, {"extra_blank_page": True}, {"sayfa_duzeni"}),
    ({"firma_adres": "", "vergi_no": ""}, {}, {"firma_adres", "vergi_no"}),
    ({"ad_soyad": "Ahmet Kaya"}, {}, {"ad_soyad"}),
    ({"baslangic": "12.07.2027"}, {}, {"tarihler"}),
    ({"cumartesi": "Evet"}, {}, {"cumartesi"}),
])
def test_hatali_varyantlar_yakalanir(fields, kwargs, expected):
    r = run_checks(FORM, sd.application_form_pdf({**FIELDS, **fields}, **kwargs), excel_bytes=EXCEL, submitted_on=SUBMITTED)
    assert _failed(r) == expected
    # Yalnızca "kritik" bir kontrol kalırsa öğrenciye geri gönderilir; "uyarı"lar komisyona not olarak gider
    critical = any(c.severity == "kritik" for c in CHECKS if c.id in expected)
    assert r["decision"] == ("duzeltme" if critical else "inceleme")


def test_gec_basvuru_ve_ek2_eksik():
    r = run_checks({**FORM, "paid": True}, sd.application_form_pdf(FIELDS), excel_bytes=EXCEL, submitted_on=date(2027, 6, 28))
    assert _failed(r) == {"basvuru_zamani", "ek2"}


def test_taranmis_belge_komisyona_birakilir():
    """Kural tabanlı sağlayıcı taranmış belgeyi okuyamaz; 'eksik' demek yerine 'belirsiz' işaretler."""
    r = run_checks(FORM, sd.application_form_pdf(FIELDS, scanned=True), excel_bytes=EXCEL, submitted_on=SUBMITTED)
    assert r["is_scanned"] is True
    assert r["decision"] == "inceleme"
    assert r["summary"]["belirsiz"] >= 20


def test_taranmis_belge_yz_ile_okunur():
    class FakeVision:
        name, can_read_documents, has_vision = "sahte-yz", True, True

        def read_application_document(self, pdf, text):
            return {"fields": {**FIELDS, "form_kodu": "STJ-F01 Rev.4"},
                    "signatures": {"ogrenci_imza": True, "firma_imza": True, "firma_kase": False}, "notes": ["kaşe yok"]}

    r = run_checks(FORM, sd.application_form_pdf(FIELDS, scanned=True), excel_bytes=EXCEL, submitted_on=SUBMITTED,
                   provider=FakeVision())
    assert _failed(r) == {"firma_kase"}
    assert r["provider"] == "sahte-yz"
    assert r["ai_notes"] == ["kaşe yok"]


def test_yz_hatasi_kontrolu_durdurmaz():
    class Broken:
        name, can_read_documents, has_vision = "bozuk", True, True

        def read_application_document(self, pdf, text):
            raise TimeoutError

    r = run_checks(FORM, sd.application_form_pdf(FIELDS), excel_bytes=EXCEL, submitted_on=SUBMITTED, provider=Broken())
    assert r["decision"] == "inceleme"
    assert "ulaşılamadı" in r["ai_notes"][0]


def test_tc_algoritmasi():
    assert valid_tc(sd.make_tc(42))
    assert not valid_tc("12345678901")
    assert not valid_tc("01234567890")


def test_kisisel_veri_maskeleme():
    tc = sd.make_tc(3)
    out = mask_pii(f"TC {tc}, tel 0532 111 22 33, mail a.b@ornek.com")
    assert tc not in out and "0532" not in out and "@" not in out
