"""The administrator's Storage page: how much space the app's data takes, overall and per game. Read-only."""

from fastapi import APIRouter, Depends, Request
from sqlmodel import Session

from app.db import get_session
from app.deps import require_admin
from app.models import User
from app.services.storage import human_size, percent, storage_report
from app.web import render

router = APIRouter()


@router.get("/storage")
def storage_page(request: Request, admin: User = Depends(require_admin), session: Session = Depends(get_session)):
    report = storage_report(session, request.app.state.settings.data_dir)
    return render(request, "storage.html", user=admin, report=report, size=human_size, percent=percent)
