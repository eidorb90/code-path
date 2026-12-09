from fastapi import FastAPI, Request, HTTPException
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import asyncio
from pathlib import Path
from alembic import command
from alembic.config import Config
from Workers import GitRepoWorker, fail_stuck_scans
from auth.routes import router as auth_router
from users.routes import router as users_router
from ui.routes import router as ui_router
from repo.routes import app as repo_router
from repo.routes import REPO_QUEUE
from scans.routes import router as scans_router
from problems.routes import router as problems_router
from practice.routes import router as practice_router

BASE_REPO_DIR = "uploads/repos"
ALEMBIC_INI = Path(__file__).parent / "alembic.ini"


# ============== Migrations ==========
def run_migrations():
    # brings the database up to the latest version in migrations/versions
    alembic_config = Config(str(ALEMBIC_INI))
    command.upgrade(alembic_config, "head")
    print("Database migrations done")


# ============== Master Worker ==========
@asynccontextmanager
async def lifespan(app: FastAPI):
    run_migrations()
    fail_stuck_scans()

    git_repo_worker_instance = GitRepoWorker(REPO_QUEUE)
    git_repo_worker = asyncio.create_task(git_repo_worker_instance.work())
    print("Repo worker created")

    yield 

    git_repo_worker.cancel()
    await asyncio.gather(git_repo_worker, return_exceptions=True)

# ========== Initialize ===========
app = FastAPI(lifespan=lifespan)
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="app/static"), name="static")


app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(users_router, prefix="/users", tags=["users"])
app.include_router(ui_router, prefix="", tags=["ui"])
app.include_router(repo_router, prefix="/repo", tags=["repo"])
app.include_router(scans_router, prefix="/api", tags=["scans"])
app.include_router(problems_router, prefix="/api", tags=["problems"])
app.include_router(practice_router, prefix="/practice", tags=["practice"])

@app.exception_handler(HTTPException)
async def redirect_unauthorized_to_login(request: Request, exc: HTTPException):
    if exc.status_code == 401:
        if request.headers.get("hx-request"):
            response = HTMLResponse(status_code=401)
            response.headers["HX-Redirect"] = "/login/"
            return response
        return RedirectResponse(url="/login/", status_code=303)
    return HTMLResponse(content=exc.detail, status_code=exc.status_code)

