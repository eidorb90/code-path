from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from contextlib import asynccontextmanager
import asyncio

from ProjectAnalyzer import ProjectAnalyzer
from Queue import GitRepoQueue
from Workers import GitRepoJob
from Workers import GitRepoWorker
from auth.routes import router as auth_router
from users.routes import router as users_router
BASE_REPO_DIR = "uploads/repos"
REPO_QUEUE = GitRepoQueue()


# ============== Master Worker ==========
@asynccontextmanager
async def lifespan(app: FastAPI):
    git_repo_worker = asyncio.create_task(GitRepoWorker(REPO_QUEUE))

    yield 

    git_repo_worker.cancel()
    await asyncio.gather(git_repo_worker, return_exceptions=True)

# ========== Initialize ===========
app = FastAPI(lifespan=lifespan)
templates = Jinja2Templates(directory="templates")
app.mount("/static", StaticFiles(directory="static"), name="static")


app.include_router(auth_router, prefix="/auth", tags=["auth"])
app.include_router(users_router, prefix="/users", tags=["users"])
# ================= Routes ==============
@app.get("/")
def read_root(request: Request):
    context = {"request": request, "title": "Home Page", "username": "John Doe"}
    return templates.TemplateResponse(name="index.html", context=context, request=request)


@app.get("/analyze_project/{proj_id}")
def read_item(proj_id):
    project_path = f"./{proj_id}"
    pa = ProjectAnalyzer(project_path)
    findings = pa.analyze_project()
    return findings

@app.post("/upload_git_dir/")
def clone_repo(username, repo_url):
    REPO_QUEUE.enqueue(GitRepoJob(user=username, repo_link=repo_url))

