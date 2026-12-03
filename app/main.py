from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import asyncio
from Workers import GitRepoWorker
from auth.routes import router as auth_router
from users.routes import router as users_router
from ui.routes import router as ui_router
from repo.routes import app as repo_router
from repo.routes import REPO_QUEUE

BASE_REPO_DIR = "uploads/repos"


# ============== Master Worker ==========
@asynccontextmanager
async def lifespan(app: FastAPI):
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

