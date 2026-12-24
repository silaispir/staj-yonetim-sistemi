"""Veritabanı modelleri."""
from __future__ import annotations

import enum
from datetime import date, datetime, timezone

from sqlalchemy import JSON, Boolean, Date, DateTime, Enum, ForeignKey, Integer, LargeBinary, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Role(str, enum.Enum):
    OGRENCI = "ogrenci"
    KOMISYON = "komisyon"


class AppStatus(str, enum.Enum):
    """Staj başvurusunun yaşam döngüsü (durum makinesi `services/workflow.py` içinde)."""

    YZ_DUZELTME = "yz_duzeltme"              # Yapay zekâ eksik buldu, öğrenci düzeltmeli
    INCELEMEDE = "incelemede"                # Komisyon incelemesi bekleniyor
    DUZELTME_ISTENDI = "duzeltme_istendi"    # Komisyon düzeltme istedi
    ONAYLANDI = "onaylandi"                  # Evrak onaylandı, staj bürosuna gönderilecek
    STAJ_BUROSUNDA = "staj_burosunda"        # Sigorta girişi için staj bürosuna gönderildi
    STAJDA = "stajda"                        # Onay belgesi yüklendi, staj sürüyor
    DEFTER_INCELEMEDE = "defter_incelemede"  # Staj defteri yüklendi
    DEFTER_DUZELTME = "defter_duzeltme"      # Defterde reddedilen sayfalar var
    STAJ_ONAYLANDI = "staj_onaylandi"        # Komisyon stajı onayladı
    AKTARILDI = "aktarildi"                  # Danışman listesine aktarıldı — süreç tamam
    IPTAL = "iptal"

    @property
    def label(self) -> str:
        return STATUS_LABELS[self]

    @property
    def color(self) -> str:
        return STATUS_COLORS[self]


STATUS_LABELS = {
    AppStatus.YZ_DUZELTME: "Ön kontrolde eksik bulundu",
    AppStatus.INCELEMEDE: "Komisyon incelemesinde",
    AppStatus.DUZELTME_ISTENDI: "Düzeltme istendi",
    AppStatus.ONAYLANDI: "Evraklar onaylandı",
    AppStatus.STAJ_BUROSUNDA: "Staj bürosuna gönderildi",
    AppStatus.STAJDA: "Staj devam ediyor",
    AppStatus.DEFTER_INCELEMEDE: "Staj defteri incelemede",
    AppStatus.DEFTER_DUZELTME: "Defterde düzeltme istendi",
    AppStatus.STAJ_ONAYLANDI: "Staj onaylandı",
    AppStatus.AKTARILDI: "Tamamlandı — danışman not girişi bekleniyor",
    AppStatus.IPTAL: "İptal edildi",
}
STATUS_COLORS = {
    AppStatus.YZ_DUZELTME: "red",
    AppStatus.INCELEMEDE: "amber",
    AppStatus.DUZELTME_ISTENDI: "red",
    AppStatus.ONAYLANDI: "blue",
    AppStatus.STAJ_BUROSUNDA: "blue",
    AppStatus.STAJDA: "teal",
    AppStatus.DEFTER_INCELEMEDE: "amber",
    AppStatus.DEFTER_DUZELTME: "red",
    AppStatus.STAJ_ONAYLANDI: "green",
    AppStatus.AKTARILDI: "green",
    AppStatus.IPTAL: "gray",
}


class DocKind(str, enum.Enum):
    BASVURU_FORMU = "basvuru_formu"
    EK2_UCRET = "ek2_ucret"
    BILGI_EXCEL = "bilgi_excel"
    ONAY_BELGESI = "onay_belgesi"
    STAJ_DEFTERI = "staj_defteri"
    SICIL_FISI = "sicil_fisi"

    @property
    def label(self) -> str:
        return {
            "basvuru_formu": "Staj başvuru formu",
            "ek2_ucret": "Ek-2 Ücret formu",
            "bilgi_excel": "Öğrenci bilgi Excel dosyası",
            "onay_belgesi": "Onaylı staj kabul belgesi",
            "staj_defteri": "Staj defteri",
            "sicil_fisi": "Staj sicil fişi",
        }[self.value]


class QuestionStatus(str, enum.Enum):
    YZ_YANITLADI = "yz_yanitladi"      # Sistem bilgi tabanından yanıtladı, komisyon kontrolü bekliyor
    YANIT_BEKLIYOR = "yanit_bekliyor"  # Sistem yanıtlayamadı, komisyona düştü
    DOGRULANDI = "dogrulandi"          # Komisyon sistem yanıtını doğruladı
    YANITLANDI = "yanitlandi"          # Komisyon kendisi yanıtladı / düzeltti
    KONU_DISI = "konu_disi"            # Staj dışı soru


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    role: Mapped[Role] = mapped_column(Enum(Role), default=Role.OGRENCI)
    email: Mapped[str] = mapped_column(String(200), unique=True, index=True)
    password_hash: Mapped[str] = mapped_column(String(200))
    full_name: Mapped[str] = mapped_column(String(200))
    student_no: Mapped[str | None] = mapped_column(String(30), unique=True)
    program: Mapped[str | None] = mapped_column(String(200))
    advisor_name: Mapped[str | None] = mapped_column(String(200))
    phone: Mapped[str | None] = mapped_column(String(30))
    telegram_chat_id: Mapped[str | None] = mapped_column(String(50))
    notify_email: Mapped[bool] = mapped_column(Boolean, default=True)
    notify_telegram: Mapped[bool] = mapped_column(Boolean, default=False)
    kvkk_consent_at: Mapped[datetime | None] = mapped_column(DateTime)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    applications: Mapped[list[Application]] = relationship(back_populates="student", foreign_keys="Application.student_id")

    @property
    def is_staff(self) -> bool:
        return self.role == Role.KOMISYON


class Application(Base):
    __tablename__ = "applications"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    status: Mapped[AppStatus] = mapped_column(Enum(AppStatus), default=AppStatus.INCELEMEDE, index=True)

    # Öğrencinin web formuna girdiği bilgiler (belgeyle çapraz kontrol edilir)
    tc_no: Mapped[str] = mapped_column(String(11))
    phone: Mapped[str] = mapped_column(String(30))
    internship_type: Mapped[str] = mapped_column(String(50), default="Staj I")
    company_name: Mapped[str] = mapped_column(String(300))
    company_address: Mapped[str] = mapped_column(Text)
    company_phone: Mapped[str] = mapped_column(String(30))
    company_email: Mapped[str] = mapped_column(String(200))
    supervisor_name: Mapped[str] = mapped_column(String(200))
    supervisor_title: Mapped[str] = mapped_column(String(200))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    workdays: Mapped[int] = mapped_column(Integer)
    saturday_included: Mapped[bool] = mapped_column(Boolean, default=False)
    paid: Mapped[bool] = mapped_column(Boolean, default=False)

    # Ön kontrol (yapay zekâ) sonucu
    ai_report: Mapped[dict | None] = mapped_column(JSON)
    student_objection: Mapped[str | None] = mapped_column(Text)  # "İmzam tam, sistem göremiyor" vb.
    commission_note: Mapped[str | None] = mapped_column(Text)

    # Staj defteri değerlendirmesi
    logbook_summary: Mapped[dict | None] = mapped_column(JSON)
    logbook_rejected_pages: Mapped[list | None] = mapped_column(JSON)
    logbook_note: Mapped[str | None] = mapped_column(Text)

    # Staj sicil fişi ön kontrolü (işyerinin verdiği puanlar ve sonuç dahil)
    record_sheet_report: Mapped[dict | None] = mapped_column(JSON)

    batch_id: Mapped[int | None] = mapped_column(ForeignKey("batches.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    internship_approved_at: Mapped[datetime | None] = mapped_column(DateTime)
    transferred_at: Mapped[datetime | None] = mapped_column(DateTime)

    student: Mapped[User] = relationship(back_populates="applications", foreign_keys=[student_id])
    documents: Mapped[list[Document]] = relationship(back_populates="application", order_by="Document.uploaded_at", cascade="all, delete-orphan")
    history: Mapped[list[StatusEvent]] = relationship(back_populates="application", order_by="StatusEvent.created_at", cascade="all, delete-orphan")
    batch: Mapped[Batch | None] = relationship(back_populates="applications")

    def active_doc(self, kind: DocKind) -> Document | None:
        docs = [d for d in self.documents if d.kind == kind and d.is_active]
        return docs[-1] if docs else None


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    kind: Mapped[DocKind] = mapped_column(Enum(DocKind))
    original_name: Mapped[str] = mapped_column(String(300))
    stored_name: Mapped[str] = mapped_column(String(100), unique=True)
    mime: Mapped[str] = mapped_column(String(100))
    size: Mapped[int] = mapped_column(Integer)
    sha256: Mapped[str] = mapped_column(String(64))
    page_count: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    uploaded_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    uploaded_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    application: Mapped[Application] = relationship(back_populates="documents")


class StatusEvent(Base):
    """Başvurunun durum geçmişi (zaman çizelgesi)."""

    __tablename__ = "status_events"

    id: Mapped[int] = mapped_column(primary_key=True)
    application_id: Mapped[int] = mapped_column(ForeignKey("applications.id"), index=True)
    from_status: Mapped[AppStatus | None] = mapped_column(Enum(AppStatus))
    to_status: Mapped[AppStatus] = mapped_column(Enum(AppStatus))
    note: Mapped[str | None] = mapped_column(Text)
    actor_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    application: Mapped[Application] = relationship(back_populates="history")
    actor: Mapped[User | None] = relationship()


class Batch(Base):
    """Staj bürosuna toplu gönderim (tek Excel, tek e-posta)."""

    __tablename__ = "batches"

    id: Mapped[int] = mapped_column(primary_key=True)
    recipient: Mapped[str] = mapped_column(String(200))
    excel_stored_name: Mapped[str] = mapped_column(String(100))
    created_by_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)

    applications: Mapped[list[Application]] = relationship(back_populates="batch")


class Notification(Base):
    __tablename__ = "notifications"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    title: Mapped[str] = mapped_column(String(300))
    body: Mapped[str] = mapped_column(Text)
    link: Mapped[str | None] = mapped_column(String(300))
    channels: Mapped[list | None] = mapped_column(JSON)  # ["web", "email", "telegram"]
    read_at: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Question(Base):
    """Chatbot'a sorulan sorular ve yanıt akışı."""

    __tablename__ = "questions"

    id: Mapped[int] = mapped_column(primary_key=True)
    student_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), index=True)
    text: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    status: Mapped[QuestionStatus] = mapped_column(Enum(QuestionStatus), index=True)
    sources: Mapped[list | None] = mapped_column(JSON)
    confidence: Mapped[float | None] = mapped_column()
    answered_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    answered_at: Mapped[datetime | None] = mapped_column(DateTime)

    student: Mapped[User | None] = relationship(foreign_keys=[student_id])


class KnowledgeItem(Base):
    """Chatbot bilgi tabanı: yönerge maddeleri + komisyonun onayladığı soru-cevaplar."""

    __tablename__ = "knowledge_items"

    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))  # "yonerge" | "sss"
    title: Mapped[str] = mapped_column(String(300))
    content: Mapped[str] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(300))
    is_active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SettingKV(Base):
    __tablename__ = "settings"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text)


class AuditLog(Base):
    """KVKK: kişisel veriye kim, ne zaman, ne amaçla erişti?"""

    __tablename__ = "audit_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"))
    action: Mapped[str] = mapped_column(String(100))
    target: Mapped[str | None] = mapped_column(String(200))
    ip: Mapped[str | None] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)

    user: Mapped[User | None] = relationship()


class StoredFile(Base):
    """Dosya içeriği (STORAGE_BACKEND=db). Kalıcı diski olmayan barındırmalarda yüklenen belgeler burada tutulur."""

    __tablename__ = "stored_files"

    name: Mapped[str] = mapped_column(String(100), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary)
    size: Mapped[int] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
