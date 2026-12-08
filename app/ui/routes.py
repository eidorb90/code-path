from typing import Annotated
from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, status, Request
from pathlib import Path
from fastapi.security import OAuth2PasswordRequestForm
from sqlalchemy.orm import Session
from users.models import User
from fastapi.responses import FileResponse, HTMLResponse, RedirectResponse
from auth.dependencies import get_current_user, get_db
from scans.models import Repo, Scan, Finding
from scans.utils import get_user_scan, get_user_repo, with_explanations, create_scan
from problems.models import Problem, Submission
from problems.utils import get_user_problem, get_user_submission, get_solved_ids, to_response
from problems.utils import submission_response, grade_submission
from problems.routes import MAX_CODE_LENGTH
from repo.routes import REPO_QUEUE
from Workers import GitRepoJob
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


# ============== Practice ==========
PRACTICE_TABS = ["finding", "challenge", "quiz"]


def get_latest_scan(db: Session, user: User):
    # the newest finished scan across all of this user's repos
    return db.query(Scan).join(Repo, Scan.repo_id == Repo.id).filter(
        Repo.user_id == user.id,
        Scan.status == "done"
    ).order_by(Scan.id.desc()).first()


def result_response(request: Request, submission=None, error: str | None = None):
    return templates.TemplateResponse(
        request,
        name="practice_result.html",
        context={"request": request, "submission": submission, "error": error}
    )


@router.get("/practice/", response_class=HTMLResponse)
def practice(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
    scan_id: int | None = None,
    finding_id: int | None = None,
    tab: str = "finding"
):
    if scan_id is None:
        scan = get_latest_scan(db, current_user)
    else:
        scan = get_user_scan(db, current_user, scan_id)
        if not scan:
            raise HTTPException(status_code=404, detail="Scan not found")

    context = {"request": request, "title": "Practice", "scan": scan}
    if not scan or scan.status != "done":
        return templates.TemplateResponse(request, name="practice.html", context=context)

    top = db.query(Finding).filter(Finding.scan_id == scan.id, Finding.rank.isnot(None)).order_by(Finding.rank).all()
    findings = with_explanations(db, top)

    # one query for all the problems instead of one per finding
    problems = db.query(Problem).filter(Problem.finding_id.in_([f.id for f in findings])).all()
    problems_by_finding = {p.finding_id: p for p in problems}
    solved = get_solved_ids(db, current_user, [p.id for p in problems])
    solved_findings = {p.finding_id for p in problems if p.id in solved}

    # first finding is picked when none is asked for (or the id isn't in this scan)
    finding = next((f for f in findings if f.id == finding_id), findings[0] if findings else None)

    problem = None
    last_submission = None
    if finding and finding.id in problems_by_finding:
        problem_row = problems_by_finding[finding.id]
        problem = to_response(problem_row, problem_row.id in solved)
        last_submission = db.query(Submission).filter(
            Submission.problem_id == problem_row.id,
            Submission.user_id == current_user.id
        ).order_by(Submission.id.desc()).first()

    context.update({
        "repo": db.query(Repo).filter(Repo.id == scan.repo_id).first(),
        "findings": findings,
        "finding": finding,
        "problem": problem,
        "solved_findings": solved_findings,
        "submission": submission_response(last_submission) if last_submission else None,
        "tab": tab if tab in PRACTICE_TABS else "finding",
        "total_findings": db.query(Finding).filter(Finding.scan_id == scan.id).count(),
    })
    return templates.TemplateResponse(request, name="practice.html", context=context)


@router.post("/practice/problems/{problem_id}/submit/", response_class=HTMLResponse)
def practice_submit(
    request: Request,
    problem_id: int,
    code: Annotated[str, Form()],
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    # same checks as POST /api/problems/{id}/submissions/ but returns html for htmx
    problem = get_user_problem(db, current_user, problem_id)
    if not problem:
        return result_response(request, error="Problem not found.")
    if not code.strip():
        return result_response(request, error="Your submission is empty.")
    if len(code) > MAX_CODE_LENGTH:
        return result_response(request, error=f"Your submission is over {MAX_CODE_LENGTH} characters.")

    submission = Submission(problem_id=problem.id, user_id=current_user.id, code=code, status="queued")
    db.add(submission)
    db.commit()
    db.refresh(submission)

    background_tasks.add_task(grade_submission, submission.id)
    return result_response(request, submission=submission_response(submission))


@router.get("/practice/submissions/{submission_id}/", response_class=HTMLResponse)
def practice_result(
    request: Request,
    submission_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    # practice_result.html keeps polling this until judge0 is done
    submission = get_user_submission(db, current_user, submission_id)
    if not submission:
        return result_response(request, error="Submission not found.")
    return result_response(request, submission=submission_response(submission))


@router.post("/practice/repos/{repo_id}/rescan/", response_class=HTMLResponse)
def practice_rescan(
    repo_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    repo = get_user_repo(db, current_user, repo_id)
    if not repo:
        return '<span class="fail-text">Repo not found.</span>'

    scan = create_scan(db, current_user, repo.owner, repo.name)
    REPO_QUEUE.enqueue(GitRepoJob(scan_id=scan.id))
    return '<span class="pass-text">Re-scan queued! Your new results show up here when it finishes.</span>'
