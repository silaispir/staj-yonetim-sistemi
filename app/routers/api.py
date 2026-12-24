"""JSON uç noktaları: chatbot ve yetkili dosya indirme."""
from __future__ import annotations

import time

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import DocKind, Document, QuestionStatus, User
from app.security import audit, client_ip, current_user, require_user, verify_csrf
from app.services import chatbot, settings_store, storage
from app.services.ai import get_provider

router = APIRouter()


class ChatIn(BaseModel):
    question: str = Field(min_length=2, max_length=2000)


_RATE: dict[str, list[float]] = {}
RATE_LIMIT = 12  # dakikada en fazla soru (oturum başına)


def _rate_limited(key: str) -> bool:
    now = time.time()
    hits = [t for t in _RATE.get(key, []) if now - t < 60]
    hits.append(now)
    _RATE[key] = hits
    return len(hits) > RATE_LIMIT


@router.post("/api/chat", dependencies=[Depends(verify_csrf)])
def chat(payload: ChatIn, request: Request, user: User | None = Depends(current_user), db: Session = Depends(get_db)):
    key = f"u{user.id}" if user else f"ip{client_ip(request) or '-'}"
    if _rate_limited(key):
        raise HTTPException(429, "Çok fazla soru gönderdiniz, lütfen bir dakika bekleyin.")
    provider = get_provider(settings_store.get(db, "ai_provider"))
    q = chatbot.ask(db, user, payload.question, provider)
    answer = q.answer or ""
    if q.status == QuestionStatus.YANIT_BEKLIYOR and not user:
        answer += " Yanıtı alabilmek için lütfen giriş yapıp sorunuzu tekrar gönderin."
    return {"id": q.id, "status": q.status.value, "answer": answer}


@router.get("/dosya/{doc_id}")
def download(doc_id: int, request: Request, user: User = Depends(require_user), db: Session = Depends(get_db)):
    doc = db.get(Document, doc_id)
    if not doc or (not user.is_staff and doc.application.student_id != user.id):
        raise HTTPException(404, "Belge bulunamadı")
    if doc.kind == DocKind.SICIL_FISI and not user.is_staff:
        # Sicil fişi işyerinin gizli değerlendirmesidir; öğrenci açamaz (Madde 12)
        raise HTTPException(403, "Sicil fişini yalnızca staj komisyonu görüntüleyebilir.")
    audit(db, request, user, "belge_goruntuleme", f"document:{doc.id}")
    db.commit()
    data = storage.read(doc.stored_name)
    disposition = "inline" if doc.mime == "application/pdf" else "attachment"
    safe_name = doc.original_name.encode("ascii", "ignore").decode() or f"belge_{doc.id}"
    return Response(data, media_type=doc.mime, headers={
        "Content-Disposition": f'{disposition}; filename="{safe_name}"',
        "Cache-Control": "no-store",
        "X-Content-Type-Options": "nosniff",
    })
