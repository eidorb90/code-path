import textwrap
from typing import Annotated
from fastapi import APIRouter, Depends, Form, HTTPException, Request, BackgroundTasks
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates
from sqlalchemy.orm import Session
from auth.dependencies import get_current_user, get_db
from users.models import User
from scans.utils import get_user_scan, get_user_finding, get_user_repo, create_scan
from problems.models import Submission
from problems.utils import get_user_problem, get_user_submission, grade_submission
from problems.routes import MAX_CODE_LENGTH
from repo.routes import REPO_QUEUE
from Workers import GitRepoJob
from .utils import SCAN_RUNNING, get_latest_scan, get_last_done_scan, get_top_findings, get_solved_findings
from .utils import build_workspace, submission_results, get_repo, count_problems

router = APIRouter()

templates = Jinja2Templates(directory="app/templates")
# scanner snippets start mid function, this strips the extra indent before showing them
templates.env.filters["dedent"] = textwrap.dedent

LEFT_TABS = ("finding", "challenge", "quiz")
# the pages a re-scan can send the student back to when it's done
SCAN_PAGES = {"practice": "/practice/", "report": "/report/", "dashboard": "/"}


def page_name(page: str):
    return page if page in SCAN_PAGES else "practice"


# ============== Page ==========
@router.get("/", response_class=HTMLResponse)
def practice_page(
    request: Request,
    current_user: Annotated[User, Depends(get_current_user)],
    scan_id: int | None = None,
    finding_id: int | None = None,
    db: Session = Depends(get_db)
):
    scan = get_user_scan(db, current_user, scan_id) if scan_id else get_latest_scan(db, current_user)

    running_scan = None
    if scan and not scan_id and scan.status in SCAN_RUNNING:
        previous = get_last_done_scan(db, scan)
        if previous:
            running_scan, scan = scan, previous

    context = {"request": request, "title": "Practice", "scan": scan, "findings": [], "workspace": None, "running_scan": running_scan}

    if scan and scan.status == "done":
        findings = get_top_findings(db, scan)
        selected = next((f for f in findings if f.id == finding_id), findings[0] if findings else None)
        context["findings"] = findings
        context["solved"] = get_solved_findings(db, current_user, findings)
        context["repo"] = get_repo(db, scan)
        context["problem_count"] = count_problems(db, scan)
        context["selected"] = selected
        if selected:
            context["workspace"] = build_workspace(db, current_user, selected)

    context["running"] = scan is not None and scan.status in SCAN_RUNNING
    return templates.TemplateResponse(request, name="practice.html", context=context)


# ============== Finding Tabs ==========
@router.get("/findings/{finding_id}/", response_class=HTMLResponse)
def workspace(
    request: Request,
    finding_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    # swaps the left panel + editor when the student clicks a finding at the top
    finding = get_user_finding(db, current_user, finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    # the finding tabs come back too so the active one moves without any js
    scan = get_user_scan(db, current_user, finding.scan_id)
    findings = get_top_findings(db, scan)
    context = {
        "request": request,
        "scan": scan,
        "findings": findings,
        "solved": get_solved_findings(db, current_user, findings),
        "selected": finding,
        "workspace": build_workspace(db, current_user, finding),
    }
    return templates.TemplateResponse(request, name="practice/workspace.html", context=context)


@router.get("/findings/{finding_id}/{tab}/", response_class=HTMLResponse)
def left_tab(
    request: Request,
    finding_id: int,
    tab: str,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    if tab not in LEFT_TABS and tab != "editor":
        raise HTTPException(status_code=404, detail="Tab not found")

    finding = get_user_finding(db, current_user, finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")

    # the editor uses this too, Reset just reloads the starter code
    name = "practice/editor.html" if tab == "editor" else "practice/left_panel.html"
    context = {"request": request, "tab": tab, "workspace": build_workspace(db, current_user, finding)}
    return templates.TemplateResponse(request, name=name, context=context)


# ============== Submissions ==========
@router.post("/problems/{problem_id}/submit/", response_class=HTMLResponse)
def submit_code(
    request: Request,
    problem_id: int,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    code: Annotated[str, Form()] = "",
    db: Session = Depends(get_db)
):
    problem = get_user_problem(db, current_user, problem_id)
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")

    error = None
    if not code.strip():
        error = "Your code is empty, write your answer then submit."
    elif len(code) > MAX_CODE_LENGTH:
        error = f"Your code is over {MAX_CODE_LENGTH} characters."
    if error:
        return templates.TemplateResponse(request, name="practice/result.html", context={"request": request, "error": error})

    submission = Submission(problem_id=problem.id, user_id=current_user.id, code=code, status="queued")
    db.add(submission)
    db.commit()
    db.refresh(submission)

    background_tasks.add_task(grade_submission, submission.id)
    context = {"request": request, "submission": submission, "problem": problem, "results": []}
    return templates.TemplateResponse(request, name="practice/result.html", context=context)


@router.get("/submissions/{submission_id}/", response_class=HTMLResponse)
def submission_status(
    request: Request,
    submission_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    # the result panel polls this until judge0 is done
    submission = get_user_submission(db, current_user, submission_id)
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")

    context = {
        "request": request,
        "submission": submission,
        "problem": get_user_problem(db, current_user, submission.problem_id),
        "results": submission_results(submission),
        "live": True,  # only polled results update the tab + chip, see result.html
    }
    return templates.TemplateResponse(request, name="practice/result.html", context=context)


# ============== Re-scan ==========
@router.post("/repos/{repo_id}/rescan/", response_class=HTMLResponse)
def rescan(
    request: Request,
    repo_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    page: str = "practice",
    db: Session = Depends(get_db)
):
    repo = get_user_repo(db, current_user, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repo not found")

    scan = create_scan(db, current_user, repo.owner, repo.name)
    REPO_QUEUE.enqueue(GitRepoJob(scan_id=scan.id))
    context = {"request": request, "scan": scan, "page": page_name(page)}
    return templates.TemplateResponse(request, name="practice/scan_status.html", context=context)


@router.get("/scans/{scan_id}/status/", response_class=HTMLResponse)
def scan_status(
    request: Request,
    scan_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    page: str = "practice",
    db: Session = Depends(get_db)
):
    scan = get_user_scan(db, current_user, scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")

    page = page_name(page)
    if scan.status == "done":
        # htmx loads the new scan's page, no js needed
        response = HTMLResponse("")
        response.headers["HX-Redirect"] = f"{SCAN_PAGES[page]}?scan_id={scan.id}"
        return response

    context = {"request": request, "scan": scan, "page": page}
    return templates.TemplateResponse(request, name="practice/scan_status.html", context=context)
