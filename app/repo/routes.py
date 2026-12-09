from typing import Annotated
from fastapi import APIRouter, Depends, Form
from fastapi.responses import HTMLResponse
from sqlalchemy.orm import Session
from users.models import User
from auth.dependencies import get_current_user, get_db
from scans.utils import parse_github_url, create_scan

from Queue import GitRepoQueue
from Workers import GitRepoJob

app = APIRouter()
REPO_QUEUE = GitRepoQueue()


@app.post("/upload-git-dir/", response_class=HTMLResponse)
def clone_repo(
    repo_url: Annotated[str, Form()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    parsed = parse_github_url(repo_url)
    if not parsed:
        return '<span style="color: red;">Please enter a valid GitHub URL.</span>'

    owner, name = parsed
    scan = create_scan(db, current_user, owner, name)
    REPO_QUEUE.enqueue(GitRepoJob(scan_id=scan.id))

    # same message as before, the header tells the dashboard to show the new scan's progress
    response = HTMLResponse('<span style="color: green;">Repository queued for cloning!</span>')
    response.headers["HX-Trigger"] = "scanQueued"
    return response
