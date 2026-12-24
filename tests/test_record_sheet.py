"""Staj sicil fişi ön kontrolü: 15 madde, onaylı başvuruyla karşılaştırma, gizlilik."""
from __future__ import annotations

from datetime import date

import pytest
from sqlalchemy import select

from app.models import AppStatus, Application, DocKind, User
from app.services import record_sheet, sample_docs as sd
from app.services.ai.base import AIProvider
from tests.conftest import csrf_of, register_student

APP = {
    "full_name": "Ayşe Yılmaz", "student_no": "220201001", "company_name": "Örnek Yazılım Teknolojileri A.Ş.",
    "start_date": date(2027, 7, 5), "end_date": date(2027, 8, 2), "workdays": 20, "supervisor_name": "Mert Aksoy",
}


def _check(provider=None, signatures=("firma_imza", "firma_kase"), scanned=False, form_code="STJ-F03 Rev.2", **fields) -> dict:
    pdf = sd.record_sheet_pdf(sd.default_record_fields(**fields), signatures=signatures, scanned=scanned, form_code=form_code)
    return record_sheet.run_checks(APP, pdf, provider)


def _failed(report: dict) -> set[str]:
    return {r["id"] for r in report["results"] if r["status"] == "kaldi"}


def test_dogru_fis_tum_kontrolleri_gecer():
    r = _check()
    assert r["total"] == 15 and r["summary"] == {"gecti": 15, "kaldi": 0, "belirsiz": 0}
    assert r["decision"] == "uygun" and r["outcome"] == "Başarılı" and r["average"] == 90.0
    assert [s["value"] for s in r["scores"]] == [95, 90, 85, 90, 90]


@pytest.mark.parametrize("kwargs, expected, decision", [
    ({"signatures": ("firma_imza",)}, {"firma_kase"}, "eksik"),
    ({"signatures": ()}, {"firma_imza", "firma_kase"}, "eksik"),
    ({"calisilan_gun": "17", "devamsizlik": "3"}, {"calisilan_gun"}, "eksik"),
    ({"calisilan_gun": "20", "devamsizlik": "2"}, {"devamsizlik"}, "incelenmeli"),
    ({"bilgi": "", "sonuc": ""}, {"puanlar", "sonuc"}, "eksik"),
    ({"genel": "120"}, {"puanlar"}, "eksik"),
    ({"ad_soyad": "Mehmet Demir", "ogrenci_no": "220201002"}, {"ad_soyad", "ogrenci_no"}, "eksik"),
    ({"firma_adi": "Bambaşka Lojistik Ltd."}, {"firma_adi"}, "eksik"),
    ({"bitis": "30.07.2027"}, {"tarihler"}, "eksik"),
    ({"duzenleme_tarihi": "20.07.2027"}, {"duzenleme_tarihi"}, "incelenmeli"),
    ({"yetkili": "Selim Kara"}, {"yetkili"}, "incelenmeli"),
    ({"form_code": "STJ-F03 Rev.1"}, {"form_surumu"}, "incelenmeli"),
])
def test_hatali_fisler_yakalanir(kwargs, expected, decision):
    r = _check(**kwargs)
    assert _failed(r) == expected
    assert r["decision"] == decision


def test_eksik_gun_mesaji_yonergeye_dayanir():
    r = _check(calisilan_gun="17", devamsizlik="3")
    msg = next(x["message"] for x in r["results"] if x["id"] == "calisilan_gun")
    assert "3 gün eksik" in msg and "Madde 13" in msg


def test_sonuc_puanlarla_celisirse_komisyona_birakilir():
    r = _check(devam="30", ilgi="40", bilgi="35", ekip="45", genel="40", sonuc="Başarılı")
    sonuc = next(x for x in r["results"] if x["id"] == "sonuc")
    assert sonuc["status"] == "belirsiz" and r["decision"] == "incelenmeli"


def test_basvuru_formu_sicil_fisi_yerine_yuklenirse_reddedilir():
    r = record_sheet.run_checks(APP, sd.application_form_pdf(sd.default_fields()))
    assert "form_turu" in _failed(r) and r["decision"] == "eksik"


def test_taranmis_fis_kuralla_okunamaz_tahmin_yurutulmez():
    r = _check(scanned=True)
    assert r["is_scanned"] and r["summary"]["kaldi"] == 0 and r["summary"]["belirsiz"] == 14
    assert r["decision"] == "incelenmeli" and r["outcome"] is None and r["average"] is None


class FakeVision(AIProvider):
    """Taranmış fişi 'okuyan' sahte görsel model: yalnızca algılar, kararı kurallar verir."""
    name = "sahte-gorsel"
    can_read_documents = has_vision = True

    def __init__(self, fields: dict, signatures: dict):
        self.fields, self.signatures = fields, signatures

    def read_record_sheet(self, pdf_bytes, text):
        return {"fields": self.fields, "signatures": self.signatures, "notes": ["Kaşe soluk çıkmış."]}

    def summarize_logbook(self, pages, analysis):
        return {}

    def answer_question(self, question, contexts, facts):
        return {}


def test_taranmis_fis_gorsel_modelle_okunur_karari_kurallar_verir():
    fields = {**sd.default_record_fields(calisilan_gun="18", devamsizlik="2"), "form_kodu": "STJ-F03 Rev.2"}
    r = _check(FakeVision(fields, {"firma_imza": True, "firma_kase": False}), scanned=True)
    assert r["provider"] == "sahte-gorsel" and r["ai_notes"] == ["Kaşe soluk çıkmış."]
    assert _failed(r) == {"calisilan_gun", "firma_kase"}  # model "geçti/kaldı" demez; eksik günü kural bulur
    assert next(x["source"] for x in r["results"] if x["id"] == "firma_kase") == "yz:sahte-gorsel"


def test_yz_hatasi_kontrolu_durdurmaz():
    class Broken(FakeVision):
        def read_record_sheet(self, pdf_bytes, text):
            raise TimeoutError("sunucu yok")

    r = _check(Broken({}, {}), scanned=True)
    assert r["provider"] == "kural" and "ulaşılamadı" in r["ai_notes"][0]


# --- komisyon ekranı ve gizlilik ----------------------------------------------------
def _internship(db) -> int:
    student = db.scalar(select(User).where(User.email == "ayse@test.edu.tr"))
    app = Application(student_id=student.id, status=AppStatus.STAJDA, tc_no=sd.make_tc(1), phone="0532 111 22 33",
                      company_name=APP["company_name"], company_address="Teknokent", company_phone="0312 444 55 66",
                      company_email="ik@ornek.com.tr", supervisor_name="Mert Aksoy", supervisor_title="Bilgisayar Mühendisi",
                      start_date=APP["start_date"], end_date=APP["end_date"], workdays=20)
    db.add(app)
    db.commit()
    return app.id


def _upload(staff_client, app_id: int, pdf: bytes):
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    return staff_client.post(f"/komisyon/basvurular/{app_id}/sicil-fisi", data={"csrf_token": tok},
                             files={"belge": ("sicil.pdf", pdf, "application/pdf")})


def test_komisyon_yukler_rapor_olusur_ogrenci_acamaz(client, staff_client, db):
    register_student(client)
    app_id = _internship(db)
    assert _upload(staff_client, app_id, sd.record_sheet_pdf(sd.default_record_fields(), signatures=("firma_imza",))).status_code == 303
    db.expire_all()
    app = db.get(Application, app_id)
    doc = app.active_doc(DocKind.SICIL_FISI)
    assert doc and app.record_sheet_report["decision"] == "eksik"

    page = staff_client.get(f"/komisyon/basvurular/{app_id}").text
    assert "İşyeri kaşesi bulunamadı." in page and "puan ortalaması 90" in page
    assert staff_client.get(f"/dosya/{doc.id}").status_code == 200

    # İşyerinin değerlendirmesi gizlidir: öğrenci belgeyi ve puanları göremez (Madde 12)
    assert client.get(f"/dosya/{doc.id}").status_code == 403
    student_page = client.get(f"/basvurularim/{app_id}").text
    assert f"/dosya/{doc.id}" not in student_page and "puan ortalaması" not in student_page
    assert "Staj sicil fişi" in student_page  # teslim alındığını görür


def test_yeniden_kontrol_ve_surumleme(client, staff_client, db):
    register_student(client)
    app_id = _internship(db)
    _upload(staff_client, app_id, sd.record_sheet_pdf(sd.default_record_fields(), signatures=()))
    _upload(staff_client, app_id, sd.record_sheet_pdf(sd.default_record_fields()))
    db.expire_all()
    app = db.get(Application, app_id)
    assert app.record_sheet_report["decision"] == "uygun"
    assert sum(1 for d in app.documents if d.kind == DocKind.SICIL_FISI) == 2  # eski sürüm silinmez

    app.record_sheet_report = None
    db.commit()
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    assert staff_client.post(f"/komisyon/basvurular/{app_id}/sicil-kontrol", data={"csrf_token": tok}).status_code == 303
    db.expire_all()
    assert db.get(Application, app_id).record_sheet_report["summary"]["gecti"] == 15


def test_staj_baslamadan_sicil_fisi_yuklenemez(client, staff_client, db):
    register_student(client)
    app_id = _internship(db)
    app = db.get(Application, app_id)
    app.status = AppStatus.INCELEMEDE
    db.commit()
    _upload(staff_client, app_id, sd.record_sheet_pdf(sd.default_record_fields()))
    db.expire_all()
    assert db.get(Application, app_id).active_doc(DocKind.SICIL_FISI) is None
