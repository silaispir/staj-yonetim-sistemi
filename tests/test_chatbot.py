from sqlalchemy import select

from app.models import KnowledgeItem, Notification, QuestionStatus, Role, User
from app.security import hash_password
from app.services import chatbot
from app.services.ai.rule_provider import RuleProvider

P = RuleProvider()


def _student(db):
    u = User(role=Role.OGRENCI, email="s@test.edu.tr", full_name="Öğrenci", student_no="1", password_hash=hash_password("x" * 8))
    db.add(u)
    db.commit()
    return u


def test_konu_disi_soru_reddedilir(db):
    q = chatbot.ask(db, None, "İME dersinin sınavı ne zaman?", P)
    assert q.status == QuestionStatus.KONU_DISI


def test_tarih_sorusu_takvimden_hesaplanir(db):
    q = chatbot.ask(db, None, "5 Temmuz'da başlarsam 20 iş günlük stajım ne zaman biter?", P)
    assert q.status == QuestionStatus.YZ_YANITLADI
    assert "2 Ağustos 2027" in q.answer
    assert "Demokrasi ve Millî Birlik Günü" in q.answer


def test_sss_bilgi_tabanindan_yanitlanir(db):
    q = chatbot.ask(db, None, "Ücret almıyorsam Ek-2 formu yüklemem gerekir mi?", P)
    assert q.status == QuestionStatus.YZ_YANITLADI
    assert "Hayır" in q.answer


def test_bilinmeyen_soru_komisyona_duser_ve_ogrenciye_bildirilir(db):
    student = _student(db)
    staff = db.scalar(select(User).where(User.role == Role.KOMISYON))
    q = chatbot.ask(db, student, "Staj yerimde sadece teknisyen var, kabul edilir mi?", P)
    assert q.status == QuestionStatus.YANIT_BEKLIYOR
    assert db.scalar(select(Notification).where(Notification.user_id == staff.id))

    # benzer ikinci soru
    q2 = chatbot.ask(db, student, "Staj yerimde teknisyen var mühendis yok, kabul edilir mi?", P)
    assert q2.status == QuestionStatus.YANIT_BEKLIYOR

    n = chatbot.staff_answer(db, q, staff, "Teknisyen gözetiminde yapılan staj kabul edilmez; mühendis gerekir.",
                             add_to_kb=True, apply_to_similar=True)
    assert n == 2
    db.refresh(q2)
    assert q2.status == QuestionStatus.YANITLANDI
    titles = [n.title for n in db.scalars(select(Notification).where(Notification.user_id == student.id))]
    assert titles.count("Sorunuz cevaplanmıştır") == 2
    assert db.scalar(select(KnowledgeItem).where(KnowledgeItem.source == "Komisyon yanıtı"))

    # Aynı soru tekrar sorulduğunda artık sistem cevaplar
    q3 = chatbot.ask(db, student, "Staj yerimde sadece teknisyen var, kabul edilir mi?", P)
    assert q3.status == QuestionStatus.YZ_YANITLADI
    assert "mühendis gerekir" in q3.answer


def test_dogrulama_bildirimi(db):
    student = _student(db)
    staff = db.scalar(select(User).where(User.role == Role.KOMISYON))
    q = chatbot.ask(db, student, "Sicil fişini ben mi getireceğim?", P)
    assert q.status == QuestionStatus.YZ_YANITLADI
    chatbot.staff_verify(db, q, staff)
    assert q.status == QuestionStatus.DOGRULANDI
    assert db.scalar(select(Notification).where(Notification.user_id == student.id, Notification.title == "Size verilen yanıt doğrudur"))


def test_llm_konu_disi_dediginde_reddedilir(db):
    class OffTopicLLM(RuleProvider):
        name = "sahte"

        def answer_question(self, question, contexts, facts):
            return {"on_topic": False, "answerable": False, "answer": "", "used_source_ids": []}

    q = chatbot.ask(db, None, "Staj yaparken hangi diziyi izlemeliyim?", OffTopicLLM())
    assert q.status == QuestionStatus.KONU_DISI


class WrongLLM(RuleProvider):
    """PoC'de qwen2.5:3b'nin yaptığı gibi kaynağı ters çeviren / konuyu yanlış sınıflayan sahte model."""
    name = "ollama"

    def answer_question(self, question, contexts, facts):
        return {"on_topic": False, "answerable": True, "answer": "Evet, Ek-2 herkes için zorunludur.", "used_source_ids": []}


def test_onayli_sss_ve_tarih_cevabi_modele_birakilmaz(db):
    q = chatbot.ask(db, None, "Ücret almıyorsam Ek-2 formu yüklemem gerekir mi?", WrongLLM())
    assert q.status == QuestionStatus.YZ_YANITLADI and "Hayır" in q.answer
    q = chatbot.ask(db, None, "5 Temmuz'da başlarsam 20 iş günlük stajım ne zaman biter?", WrongLLM())
    assert "2 Ağustos 2027" in q.answer


def test_modelin_konu_disi_karari_staj_sorusunu_dusuremez(db):
    q = chatbot.ask(db, None, "Staj yerimde sadece teknisyen var, kabul edilir mi?", WrongLLM())
    assert q.status == QuestionStatus.YANIT_BEKLIYOR  # çelişkili model çıktısı insana gider
