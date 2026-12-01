from fastapi import APIRouter
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from fastapi.staticfiles import StaticFiles
from ProjectAnalyzer import ProjectAnalyzer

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

@app.post("/upload-git-dir/")
def clone_repo(username, repo_url):
    REPO_QUEUE.enqueue(GitRepoJob(user=username, repo_link=repo_url))

