"""Öğrenci ekranları: başvuru, ön kontrol sonucu, düzeltme/itiraz, staj defteri."""
from __future__ import annotations

import re
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models import AppStatus, Application, DocKind, User
from app.security import flash, require_student, verify_csrf
from app.services import settings_store, workflow
from app.services.ai import get_provider
from app.services.calendar import get_calendar
from app.services.document_checks import valid_mobile, valid_tc
from app.services.storage import UploadError
from app.web import redirect, render

router = APIRouter()

ACTIVE = {AppStatus.YZ_DUZELTME, AppStatus.INCELEMEDE, AppStatus.DUZELTME_ISTENDI, AppStatus.ONAYLANDI,
          AppStatus.STAJ_BUROSUNDA, AppStatus.STAJDA, AppStatus.DEFTER_INCELEMEDE, AppStatus.DEFTER_DUZELTME,
          AppStatus.STAJ_ONAYLANDI}


def _own_app(db: Session, app_id: int, user: User) -> Application:
    app = db.get(Application, app_id)
    if not app or app.student_id != user.id:
        raise HTTPException(404, "Başvuru bulunamadı")
    return app


async def _read(upload: UploadFile | None) -> tuple[bytes, str] | None:
    if upload is None or not upload.filename:
        return None
    return await upload.read(), upload.filename


@router.get("/basvurularim")
def my_applications(request: Request, user: User = Depends(require_student), db: Session = Depends(get_db)):
    apps = db.scalars(select(Application).where(Application.student_id == user.id).order_by(Application.id.desc())).all()
    has_active = any(a.status in ACTIVE for a in apps)
    return render(request, "student/list.html", user=user, apps=apps, has_active=has_active)


@router.get("/basvuru/yeni")
def new_application(request: Request, user: User = Depends(require_student)):
    return render(request, "student/new.html", user=user, form={"phone": user.phone or ""}, windows=get_calendar().upcoming_windows())


@router.post("/basvuru/yeni", dependencies=[Depends(verify_csrf)])
async def create_application(
    request: Request,
    tc_no: str = Form(...), phone: str = Form(...), internship_type: str = Form(...),
    company_name: str = Form(...), company_address: str = Form(...), company_phone: str = Form(...),
    company_email: str = Form(...), supervisor_name: str = Form(...), supervisor_title: str = Form(...),
    start_date: date = Form(...), end_date: date = Form(...), saturday_included: str = Form(""), paid: str = Form(""),
    basvuru_formu: UploadFile = File(...), ek2: UploadFile | None = File(None), bilgi_excel: UploadFile | None = File(None),
    user: User = Depends(require_student), db: Session = Depends(get_db),
):
    form = dict(tc_no=tc_no.strip(), phone=phone.strip(), internship_type=internship_type, company_name=company_name.strip(),
                company_address=company_address.strip(), company_phone=company_phone.strip(),
                company_email=company_email.strip(), supervisor_name=supervisor_name.strip(),
                supervisor_title=supervisor_title.strip(), start_date=start_date, end_date=end_date,
                saturday_included=bool(saturday_included), paid=bool(paid))
    errors = []
    if not valid_tc(form["tc_no"]):
        errors.append("T.C. kimlik numarası geçersiz.")
    if not valid_mobile(form["phone"]):
        errors.append("Cep telefonu 05XX XXX XX XX biçiminde olmalı.")
    if end_date < start_date:
        errors.append("Bitiş tarihi başlangıçtan önce olamaz.")
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[A-Za-z]{2,}", form["company_email"]):
        errors.append("Firma e-posta adresi geçersiz.")
    if any(a.status in ACTIVE for a in user.applications):
        errors.append("Devam eden bir başvurunuz var. Yeni başvuru için önce mevcut süreci tamamlayın.")
    files: dict[DocKind, tuple[bytes, str]] = {}
    for kind, up in ((DocKind.BASVURU_FORMU, basvuru_formu), (DocKind.EK2_UCRET, ek2), (DocKind.BILGI_EXCEL, bilgi_excel)):
        got = await _read(up)
        if got:
            files[kind] = got
    if DocKind.BASVURU_FORMU not in files:
        errors.append("Staj başvuru formunu yüklemelisiniz.")
    if errors:
        return render(request, "student/new.html", user=user, form=form, errors=errors, windows=get_calendar().upcoming_windows(), status_code=400)

    form["workdays"] = get_calendar().count_workdays(start_date, end_date, form["saturday_included"])
    try:
        app = workflow.submit_application(db, user, form, files, get_provider(settings_store.get(db, "ai_provider")))
    except UploadError as exc:
        db.rollback()
        return render(request, "student/new.html", user=user, form=form, errors=[str(exc)], windows=get_calendar().upcoming_windows(), status_code=400)
    if app.status == AppStatus.YZ_DUZELTME:
        flash(request, "Ön kontrolde eksikler bulundu. Aşağıdaki listeyi inceleyip belgenizi düzeltin.", "warning")
    else:
        flash(request, "Başvurunuz ön kontrolden geçti ve komisyona iletildi.", "success")
    return redirect(f"/basvurularim/{app.id}")


@router.get("/basvurularim/{app_id}")
def application_detail(app_id: int, request: Request, user: User = Depends(require_student), db: Session = Depends(get_db)):
    app = _own_app(db, app_id, user)
    return render(request, "student/detail.html", user=user, app=app, DocKind=DocKind, today=date.today())


@router.post("/basvurularim/{app_id}/yeniden-yukle", dependencies=[Depends(verify_csrf)])
async def reupload(app_id: int, request: Request, basvuru_formu: UploadFile | None = File(None),
                   ek2: UploadFile | None = File(None), bilgi_excel: UploadFile | None = File(None),
                   user: User = Depends(require_student), db: Session = Depends(get_db)):
    app = _own_app(db, app_id, user)
    files = {}
    for kind, up in ((DocKind.BASVURU_FORMU, basvuru_formu), (DocKind.EK2_UCRET, ek2), (DocKind.BILGI_EXCEL, bilgi_excel)):
        got = await _read(up)
        if got:
            files[kind] = got
    if not files:
        flash(request, "En az bir dosya seçmelisiniz.", "error")
        return redirect(f"/basvurularim/{app_id}")
    try:
        workflow.resubmit(db, app, user, files, get_provider(settings_store.get(db, "ai_provider")))
        flash(request, "Belgeleriniz yeniden kontrol edildi.", "success" if app.status == AppStatus.INCELEMEDE else "warning")
    except (UploadError, workflow.WorkflowError) as exc:
        db.rollback()
        flash(request, str(exc), "error")
    return redirect(f"/basvurularim/{app_id}")


@router.post("/basvurularim/{app_id}/itiraz", dependencies=[Depends(verify_csrf)])
def objection(app_id: int, request: Request, reason: str = Form(...), user: User = Depends(require_student), db: Session = Depends(get_db)):
    app = _own_app(db, app_id, user)
    if len(reason.strip()) < 10:
        flash(request, "Lütfen itiraz gerekçenizi açıklayın (en az 10 karakter).", "error")
        return redirect(f"/basvurularim/{app_id}")
    try:
        workflow.object_to_precheck(db, app, user, reason)
        flash(request, "Başvurunuz itiraz notunuzla birlikte komisyona iletildi.", "success")
    except workflow.WorkflowError as exc:
        flash(request, str(exc), "error")
    return redirect(f"/basvurularim/{app_id}")


@router.post("/basvurularim/{app_id}/defter", dependencies=[Depends(verify_csrf)])
async def upload_logbook(app_id: int, request: Request, defter: UploadFile = File(...),
                         user: User = Depends(require_student), db: Session = Depends(get_db)):
    app = _own_app(db, app_id, user)
    try:
        data, name = await _read(defter) or (b"", "")
        workflow.upload_logbook(db, app, user, data, name, get_provider(settings_store.get(db, "ai_provider")))
        flash(request, "Staj defteriniz yüklendi ve komisyona iletildi.", "success")
    except (UploadError, workflow.WorkflowError) as exc:
        db.rollback()
        flash(request, str(exc), "error")
    return redirect(f"/basvurularim/{app_id}")
