"""Asistanın değerlendirme seti: öğrencilerin gerçekte sorduğu biçimde sorular ve beklenen yanıtlar.

Her yeni soru tipi buraya eklenir; böylece asistan "eğitildikçe" eski davranışlar bozulmaz.
Bugünün tarihi sabitlenir ki son başvuru tarihi hesapları zamanla değişmesin.
"""
from datetime import date

import pytest

from app.models import Application, AppStatus, QuestionStatus, Role, User
from app.security import hash_password
from app.services import chatbot
from app.services.ai.rule_provider import RuleProvider

P = RuleProvider()
OK, BEKLIYOR, DISI = QuestionStatus.YZ_YANITLADI, QuestionStatus.YANIT_BEKLIYOR, QuestionStatus.KONU_DISI


@pytest.fixture(autouse=True)
def sabit_gun(monkeypatch):
    monkeypatch.setattr(chatbot, "_today", lambda: date(2026, 12, 22))


CASES = [
    # (soru, beklenen durum, yanıtta geçmesi gereken ifadeler)
    ("6 temmuzda başlayabilir miyim", OK, ["Evet", "6 Temmuz 2027", "21 Haziran 2027"]),
    ("6 Temmuz'da staja başlayabilir miyim?", OK, ["Evet", "3 Ağustos 2027"]),
    ("29 haziranda başlasam olur mu", OK, ["bütünleme", "Madde 3"]),
    ("1 Mart'ta başlayabilir miyim", OK, ["uygun değil", "staj dönemine uymuyor"]),
    ("Kaç gün önceden başvurmalıyım", OK, ["15 gün", "Madde 6", "6 Haziran 2027"]),
    ("son başvuru tarihi ne zaman", OK, ["15 gün"]),
    ("erasmus stajı için ne zaman başvurmalıyım", OK, ["30 gün", "Madde 14"]),
    ("sigortamı kim yapar", OK, ["üniversite", "Madde 9", "e-Devlet"]),
    ("SGK girişim yapıldı mı nasıl anlarım", OK, ["e-Devlet"]),
    ("hafta sonu çalışırsam sayılır mı", OK, ["Cumartesi", "Pazar", "Madde 4"]),
    ("pazar günü sayılır mı", OK, ["Pazar", "sayılmaz"]),
    ("ücretli staj için ne gerekli", OK, ["Ek-2", "Madde 10"]),
    ("maaş alırsam ne yapmalıyım", OK, ["Ek-2"]),
    ("Ücret almıyorsam Ek-2 formunu yüklemem gerekir mi?", OK, ["Hayır"]),
    ("hangi belgeler gerekli", OK, ["Staj Başvuru Formu", "Excel", "Madde 6"]),
    ("evrakları nereden indiririm", OK, ["Belgeler sayfası"]),
    ("staj kaç gün", OK, ["20 iş günü", "60 iş günü", "Madde 2"]),
    ("staj defterini nasıl doldururum", OK, ["Madde 11", "imza"]),
    ("Staj defterini kaç gün içinde teslim etmeliyim?", OK, ["30 gün"]),
    ("Staj defterini elle mi yazmalıyım, bilgisayarda mı?", OK, ["bilgisayarda veya elle"]),
    ("formu doldururken nelere dikkat etmeliyim", OK, ["Madde 7", "İşyeri kaşesi var"]),
    ("kaşe olmazsa ne olur", OK, ["kaşe"]),
    ("staj süreci nasıl işliyor", OK, ["adım adım", "Sigorta girişi"]),
    ("yurt dışında staj yapabilir miyim", OK, ["Madde 14"]),
    ("sicil fişini kim getirir", OK, ["mühürlü zarf"]),
    ("notumu kim girer", OK, ["danışman", "Madde 13"]),
    ("staj yerinde mühendis olması şart mı", OK, ["Madde 5"]),
    ("annemin şirketinde staj yapabilir miyim", OK, ["komisyon onayına tabidir"]),
    ("6 ay çalıştım muaf olur muyum", OK, ["Madde 15"]),
    ("bütünlemem var staja ne zaman başlayabilirim", OK, ["bütünleme", "Madde 3"]),
    ("ne zaman staj yapabilirim", OK, ["Yaz stajı", "21 Haziran 2027"]),
    ("merhaba", OK, ["Merhaba"]),
    ("başvurum ne durumda", OK, ["giriş yap"]),
    # Konu dışı kalmalı
    ("İME dersinin sınavı ne zaman?", DISI, []),
    ("ders kaydı ne zaman", DISI, []),
    # Bilgi tabanında karşılığı yok → uydurmak yerine komisyona
    ("Staj yerimde sadece teknisyen var, kabul edilir mi?", BEKLIYOR, []),
    ("Staj yerimde teknisyen var mühendis yok, kabul edilir mi?", BEKLIYOR, []),
]


@pytest.mark.parametrize("soru,durum,ifadeler", CASES, ids=[c[0] for c in CASES])
def test_degerlendirme_seti(db, soru, durum, ifadeler):
    q = chatbot.ask(db, None, soru, P)
    assert q.status == durum, q.answer
    for ifade in ifadeler:
        assert ifade.lower() in q.answer.lower(), f"'{ifade}' yok:\n{q.answer}"


def _ogrenci_basvurusu(db, status=AppStatus.YZ_DUZELTME):
    u = User(role=Role.OGRENCI, email="ayse@test.edu.tr", full_name="Ayşe Yılmaz", student_no="220201001",
             password_hash=hash_password("x" * 8))
    db.add(u)
    db.flush()
    db.add(Application(
        student_id=u.id, status=status, tc_no="39141777694", phone="05321112233", internship_type="Staj I",
        company_name="Örnek Yazılım A.Ş.", company_address="Ankara", company_phone="03124445566",
        company_email="ik@ornek.com.tr", supervisor_name="Mert Aksoy", supervisor_title="Mühendis",
        start_date=date(2027, 7, 5), end_date=date(2027, 8, 2), workdays=20,
        ai_report={"results": [
            {"id": "firma_kase", "title": "İşyeri kaşesi var", "status": "kaldi", "message": "İşyeri kaşesi eksik."},
            {"id": "ad_soyad", "title": "Ad soyad sistemdeki bilgiyle aynı", "status": "gecti", "message": ""},
        ]},
    ))
    db.commit()
    return u


def test_ogrenciye_kendi_basvurusundan_yanit(db):
    u = _ogrenci_basvurusu(db)
    q = chatbot.ask(db, u, "Başvurum ne durumda, eksiklerim neler?", P)
    assert q.status == OK
    for ifade in ("Ön kontrolde eksik bulundu", "İşyeri kaşesi var", "İşyeri kaşesi eksik", "Madde 8"):
        assert ifade in q.answer
    assert "Ad soyad" not in q.answer  # geçen maddeler listelenmez


def test_defter_suresi_ogrencinin_bitis_tarihinden_hesaplanir(db):
    u = _ogrenci_basvurusu(db, AppStatus.STAJDA)
    q = chatbot.ask(db, u, "Staj defterini ne zamana kadar yüklemeliyim?", P)
    assert "1 Eylül 2027" in q.answer  # 2 Ağustos + 30 gün


def test_sigorta_yaniti_basvuru_durumunu_soyler(db):
    u = _ogrenci_basvurusu(db)
    q = chatbot.ask(db, u, "sigortam yapıldı mı", P)
    assert "henüz onaylanmadığı için" in q.answer


def test_kaynak_maddeler_kaydedilir(db):
    q = chatbot.ask(db, None, "sigortamı kim yapar", P)
    from app.models import KnowledgeItem
    titles = [db.get(KnowledgeItem, i).title for i in q.sources]
    assert any(t.startswith("Madde 9") for t in titles)
