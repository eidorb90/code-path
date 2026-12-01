from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from ProjectAnalyzer import ProjectAnalyzer
from typing import Annotated
from fastapi import APIRouter, Depends, Form
from fastapi.responses import HTMLResponse
from users.models import User
from auth.dependencies import get_current_user

from Queue import GitRepoQueue
from Workers import GitRepoJob

app = APIRouter()
REPO_QUEUE = GitRepoQueue()

@app.get("/analyze-project/{proj_id}")
def read_item(proj_id):
    project_path = f"./{proj_id}"
    pa = ProjectAnalyzer(project_path)
    findings = pa.analyze_project()
    return findings

@app.post("/upload-git-dir/", response_class=HTMLResponse)
def clone_repo(
    repo_url: Annotated[str, Form()],
    current_user: Annotated[User, Depends(get_current_user)], # Replace with your auth dependency
):
    if not repo_url.startswith("https://github.com"):
        return '<span style="color: red;">Please enter a valid GitHub URL.</span>'

    REPO_QUEUE.enqueue(GitRepoJob(user=current_user.username, repo_link=repo_url))
    return '<span style="color: green;">Repository queued for cloning!</span>'