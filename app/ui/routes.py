import textwrap
from fastapi import APIRouter, Depends, HTTPException, status, Request
from pathlib import Path
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from users.models import User
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from auth.dependencies import get_current_user, get_db
from .utils import build_report, build_dashboard
from fastapi.templating import Jinja2Templates
import os


router = APIRouter()

templates = Jinja2Templates(directory="app/templates")
# scanner snippets start mid function, this strips the extra indent before showing them
templates.env.filters["dedent"] = textwrap.dedent

@router.get("/", response_class=HTMLResponse)
def home(request: Request, current_user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    username = current_user.username

    context = {"request": request, "title": "Home Page", "username": username}
    context.update(build_dashboard(db, current_user))
    return templates.TemplateResponse(
        request,
        name="home.html",
        context=context,
    )

@router.get("/login/", response_class=HTMLResponse)
async def login(request: Request):
    return templates.TemplateResponse(
        request, 
        name="login.html",
        context={"request": request, "title": "Login"}
    )

@router.get("/signup/", response_class=HTMLResponse)
async def signup(request: Request):
    return templates.TemplateResponse(
        request,
        name="signup.html",
        context={"request": request, "title": "Signup"}

    )

@router.get("/report/", response_class=HTMLResponse)
def report(
    request: Request,
    current_user: User = Depends(get_current_user),
    scan_id: int | None = None,
    severity: str = "all",
    db: Session = Depends(get_db)
):
    context = {"request": request, "title": "Code-Report"}
    context.update(build_report(db, current_user, scan_id, severity))
    return templates.TemplateResponse(
        request,
        name="report.html",
        context=context
    )
