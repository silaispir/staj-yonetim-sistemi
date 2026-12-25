"""Uçtan uca senaryo: başvuru → ön kontrol → onay → staj bürosu → onay belgesi → defter → onay → aktarım."""
from __future__ import annotations

import email
import io
from datetime import date

from fastapi.testclient import TestClient
from openpyxl import load_workbook
from sqlalchemy import select

from app.config import get_settings
from app.main import app
from app.models import AppStatus, Application, Notification, StatusEvent, User
from app.services import export, sample_docs as sd
from tests.conftest import csrf_of, login, register_student

TC = sd.make_tc(11)
FIELDS = sd.default_fields(tc_no=TC, bitis="02.08.2027", duzenleme_tarihi="15.12.2026")
FORM_DATA = {
    "tc_no": TC, "phone": "0532 111 22 33", "internship_type": "Staj I", "company_name": FIELDS["firma_adi"],
    "company_address": FIELDS["firma_adres"], "company_phone": FIELDS["firma_telefon"], "company_email": FIELDS["firma_eposta"],
    "supervisor_name": FIELDS["yetkili"], "supervisor_title": FIELDS["yetkili_unvan"],
    "start_date": "2027-07-05", "end_date": "2027-08-02",
}
EXCEL = sd.info_excel([{"Öğrenci No": "220201001", "Ad Soyad": "Ayşe Yılmaz", "T.C. Kimlik No": TC, "Firma Adı": "x",
                        "Başlangıç": "05.07.2027", "Bitiş": "02.08.2027"}])


def _submit(client: TestClient, pdf: bytes):
    tok = csrf_of(client, "/basvuru/yeni")
    return client.post("/basvuru/yeni", data={**FORM_DATA, "csrf_token": tok}, files={
        "basvuru_formu": ("form.pdf", pdf, "application/pdf"),
        "bilgi_excel": ("bilgi.xlsx", EXCEL, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
    })


def _status(db, app_id: int) -> AppStatus:
    db.expire_all()
    return db.get(Application, app_id).status


def _titles(db, email_: str) -> list[str]:
    u = db.scalar(select(User).where(User.email == email_))
    return [n.title for n in db.scalars(select(Notification).where(Notification.user_id == u.id))]


def test_tam_staj_sureci(client: TestClient, staff_client: TestClient, db):
    register_student(client)
    r = _submit(client, sd.application_form_pdf(FIELDS))
    assert r.status_code == 303, r.text
    app_id = int(r.headers["location"].rsplit("/", 1)[1])
    assert _status(db, app_id) == AppStatus.INCELEMEDE

    # Komisyon onaylar
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    staff_client.post(f"/komisyon/basvurular/{app_id}/karar", data={"decision": "onay", "note": "", "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.ONAYLANDI

    # Toplu staj bürosu gönderimi: tek e-posta + Excel eki
    tok = csrf_of(staff_client, "/komisyon/basvurular?durum=onaylandi")
    staff_client.post("/komisyon/staj-burosu-gonder", data={"ids": [str(app_id)], "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.STAJ_BUROSUNDA
    mails = [email.message_from_bytes(p.read_bytes()) for p in get_settings().outbox_dir.glob("*mail.eml")]
    buro = [m for m in mails if m["To"] == "stajburosu@ornek.edu.tr"]
    assert len(buro) == 1
    attachments = [p for p in buro[0].walk() if p.get_filename()]
    assert attachments and attachments[0].get_filename().endswith(".xlsx")

    # Onaylı belge yüklenir → öğrenci stajda
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    staff_client.post(f"/komisyon/basvurular/{app_id}/onay-belgesi", data={"csrf_token": tok},
                      files={"belge": ("onay.pdf", sd.approval_pdf("A", "1", "F", date(2027, 7, 5), date(2027, 8, 2)), "application/pdf")})
    assert _status(db, app_id) == AppStatus.STAJDA

    # Öğrenci kopya sayfalı defter yükler → özet + işaret
    tok = csrf_of(client, f"/basvurularim/{app_id}")
    client.post(f"/basvurularim/{app_id}/defter", data={"csrf_token": tok},
                files={"defter": ("defter.pdf", sd.logbook_pdf("Ayşe", "Firma", date(2027, 7, 5), copy_page=True), "application/pdf")})
    assert _status(db, app_id) == AppStatus.DEFTER_INCELEMEDE
    summary = db.get(Application, app_id).logbook_summary
    assert summary["overall"] and summary["analysis"]["metrics"]["sayfa"] == 5
    assert any(f["page"] == 4 for f in summary["analysis"]["flags"]), "kopya sayfa tespit edilmeli"
    assert "Docker" in summary["technologies"]

    # Komisyon 4. sayfayı reddeder
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    staff_client.post(f"/komisyon/basvurular/{app_id}/defter-karar", data={"decision": "red", "pages": ["4"], "note": "Kopya", "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.DEFTER_DUZELTME

    # Öğrenci düzeltilmiş defteri yükler, komisyon stajı onaylar
    tok = csrf_of(client, f"/basvurularim/{app_id}")
    client.post(f"/basvurularim/{app_id}/defter", data={"csrf_token": tok},
                files={"defter": ("defter2.pdf", sd.logbook_pdf("Ayşe", "Firma", date(2027, 7, 5)), "application/pdf")})
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    staff_client.post(f"/komisyon/basvurular/{app_id}/defter-karar", data={"decision": "onay", "note": "", "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.STAJ_ONAYLANDI

    # Danışman listesine aktarım
    tok = csrf_of(staff_client, "/komisyon/basvurular?durum=staj_onaylandi")
    staff_client.post("/komisyon/aktar", data={"ids": [str(app_id)], "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.AKTARILDI
    ws = load_workbook(io.BytesIO(export.read_advisor_list())).active
    assert ws.max_row == 2 and ws.cell(2, 1).value == "220201001"

    titles = _titles(db, "ayse@test.edu.tr")
    assert "Staj evraklarınız onaylandı" in titles
    assert "Staj süreciniz tamamlandı" in titles
    history = db.scalars(select(StatusEvent).where(StatusEvent.application_id == app_id)).all()
    assert len(history) == 9


def test_ekranlar_sirayi_ve_karari_gosterir(client: TestClient, staff_client: TestClient, db):
    """Öğrenci listesi sıranın kimde olduğunu söyler; komisyon kararı mühür olarak görünür; ayrıntı sekmelidir."""
    register_student(client)
    app_id = int(_submit(client, sd.application_form_pdf(FIELDS)).headers["location"].rsplit("/", 1)[1])
    listing = client.get("/basvurularim").text
    assert "Komisyonda" in listing and "Adım 3/8: Komisyon incelemesi" in listing
    assert 'class="stamp' not in client.get(f"/basvurularim/{app_id}").text      # henüz karar yok: mühür basılmaz

    detail = staff_client.get(f"/komisyon/basvurular/{app_id}").text
    assert 'data-tabs="kontrol"' in detail and 'id="bolum-kontrol"' in detail and 'id="bolum-form"' in detail
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    staff_client.post(f"/komisyon/basvurular/{app_id}/karar", data={"decision": "onay", "note": "", "csrf_token": tok})

    page = client.get(f"/basvurularim/{app_id}").text
    assert 'class="stamp stamp-ok"' in page and "Evrak onaylandı" in page


def test_posta_sunucusu_yoksa_gonderildi_denmez(client: TestClient, staff_client: TestClient, db):
    """E-posta sunucusu ayarlı değilken liste hazırlanır ama "gönderildi" denmez; ekranlar bunu açıkça söyler."""
    register_student(client)
    app_id = int(_submit(client, sd.application_form_pdf(FIELDS)).headers["location"].rsplit("/", 1)[1])
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    staff_client.post(f"/komisyon/basvurular/{app_id}/karar", data={"decision": "onay", "note": "", "csrf_token": tok})
    staff_client.post("/komisyon/staj-burosu-gonder", data={"ids": [str(app_id)], "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.STAJ_BUROSUNDA
    page = staff_client.get("/komisyon/gonderimler").text
    assert "listesi hazırlandı, ancak" in page       # işlem sonrası uyarı: "gönderildi" denmez
    assert "E-posta sunucusu ayarlı değil" in page  # sayfadaki kalıcı not
    assert "E-posta sunucusu ayarlı değil" in staff_client.get("/komisyon/ayarlar").text


def test_eksik_evrak_duzeltme_ve_itiraz(client, staff_client, db):
    register_student(client)
    r = _submit(client, sd.application_form_pdf(FIELDS, signatures=("ogrenci_imza", "firma_imza")))
    app_id = int(r.headers["location"].rsplit("/", 1)[1])
    assert _status(db, app_id) == AppStatus.YZ_DUZELTME
    assert "Staj evraklarınızda eksiklikler tespit edildi" in _titles(db, "ayse@test.edu.tr")

    # Düzeltilmiş form yüklenir → komisyona gider
    tok = csrf_of(client, f"/basvurularim/{app_id}")
    client.post(f"/basvurularim/{app_id}/yeniden-yukle", data={"csrf_token": tok},
                files={"basvuru_formu": ("form2.pdf", sd.application_form_pdf(FIELDS), "application/pdf")})
    assert _status(db, app_id) == AppStatus.INCELEMEDE

    # Komisyon düzeltme ister (not zorunlu)
    tok = csrf_of(staff_client, f"/komisyon/basvurular/{app_id}")
    staff_client.post(f"/komisyon/basvurular/{app_id}/karar", data={"decision": "duzeltme", "note": "Kaşe okunaksız", "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.DUZELTME_ISTENDI


def test_itiraz_ile_komisyona_iletme(client, db):
    register_student(client)
    r = _submit(client, sd.application_form_pdf(FIELDS, signatures=("firma_imza", "firma_kase")))
    app_id = int(r.headers["location"].rsplit("/", 1)[1])
    assert _status(db, app_id) == AppStatus.YZ_DUZELTME
    tok = csrf_of(client, f"/basvurularim/{app_id}")
    client.post(f"/basvurularim/{app_id}/itiraz", data={"reason": "İmzam formda mevcut, tarama soluk çıkmış.", "csrf_token": tok})
    db.expire_all()
    a = db.get(Application, app_id)
    assert a.status == AppStatus.INCELEMEDE and "İmzam" in a.student_objection


def test_yetkilendirme_ve_csrf(client, db):
    register_student(client)
    r = _submit(client, sd.application_form_pdf(FIELDS))
    app_id = int(r.headers["location"].rsplit("/", 1)[1])
    doc_id = db.get(Application, app_id).documents[0].id

    with TestClient(app, follow_redirects=False) as other:
        register_student(other, no="220201099", email="baska@test.edu.tr", name="Başka Öğrenci")
        assert other.get(f"/basvurularim/{app_id}").status_code == 404
        assert other.get(f"/dosya/{doc_id}").status_code == 404
        assert other.get("/komisyon").status_code == 403

    assert client.post("/basvurularim/1/itiraz", data={"reason": "x" * 20}).status_code == 403  # CSRF yok
    with TestClient(app, follow_redirects=False) as anon:
        r = anon.get("/komisyon", follow_redirects=False)
        assert r.status_code == 303 and r.headers["location"].startswith("/giris")


def test_gecersiz_durum_gecisi(staff_client, client, db):
    register_student(client)
    r = _submit(client, sd.application_form_pdf(FIELDS))
    app_id = int(r.headers["location"].rsplit("/", 1)[1])
    tok = csrf_of(staff_client, "/komisyon")
    staff_client.post("/komisyon/aktar", data={"ids": [str(app_id)], "csrf_token": tok})
    assert _status(db, app_id) == AppStatus.INCELEMEDE  # incelemedeki başvuru aktarılamaz


def test_sahte_uzanti_reddedilir(client, db):
    register_student(client)
    r = _submit(client, b"MZ\x90\x00 bu bir exe")
    assert r.status_code == 400
    assert "uyuşmuyor" in r.text
    assert db.scalar(select(Application)) is None


def test_chat_api(client):
    tok = csrf_of(client, "/")
    r = client.post("/api/chat", json={"question": "Ücret almıyorsam Ek-2 gerekir mi?"}, headers={"X-CSRF-Token": tok})
    assert r.status_code == 200 and r.json()["status"] == "yz_yanitladi"
    r = client.post("/api/chat", json={"question": "Ek-2?"})
    assert r.status_code == 403
