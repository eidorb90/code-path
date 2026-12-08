from fastapi import APIRouter, Depends, HTTPException, status, Request
from pathlib import Path
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from users.models import User
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from auth.dependencies import get_current_user
from fastapi.templating import Jinja2Templates
import os


router = APIRouter()

templates = Jinja2Templates(directory="app/templates")

@router.get("/", response_class=HTMLResponse)
async def home(request: Request, current_user: User = Depends(get_current_user)):
    username = current_user.username

    return templates.TemplateResponse(
        request,
        name="home.html",
        context={"request": request, "title": "Home Page", "username": username},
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
async def report(request: Request):
    return templates.TemplateResponse(
        request, 
        name="report.html",
        context={"request": request, "title": "Code-Report"}
    )
