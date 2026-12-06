from typing import Annotated
from fastapi import APIRouter, Depends, HTTPException, BackgroundTasks
from sqlalchemy.orm import Session
from auth.dependencies import get_current_user, get_db
from users.models import User
from scans.utils import get_user_scan
from .models import Problem, Submission
from .schemas import ProblemSummary, ProblemResponse, SubmissionCreate, SubmissionResponse
from .utils import get_user_problem, get_user_submission, get_solved_ids, to_summary, to_response
from .utils import submission_response, grade_submission

MAX_CODE_LENGTH = 50000

router = APIRouter()


@router.get("/scans/{scan_id}/problems/", response_model=list[ProblemSummary])
def read_scan_problems(
    scan_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    scan = get_user_scan(db, current_user, scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")

    problems = db.query(Problem).filter(Problem.scan_id == scan.id).order_by(Problem.id).all()
    solved = get_solved_ids(db, current_user, [p.id for p in problems])
    return [to_summary(p, p.id in solved) for p in problems]


@router.get("/problems/{problem_id}/", response_model=ProblemResponse)
def read_problem(
    problem_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    problem = get_user_problem(db, current_user, problem_id)
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
    return to_response(problem, problem.id in get_solved_ids(db, current_user, [problem.id]))


@router.post("/problems/{problem_id}/submissions/", response_model=SubmissionResponse)
def submit_answer(
    problem_id: int,
    body: SubmissionCreate,
    background_tasks: BackgroundTasks,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    problem = get_user_problem(db, current_user, problem_id)
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")
    if not body.code.strip():
        raise HTTPException(status_code=400, detail="Submission is empty")
    if len(body.code) > MAX_CODE_LENGTH:
        raise HTTPException(status_code=400, detail=f"Submission is over {MAX_CODE_LENGTH} characters")

    submission = Submission(problem_id=problem.id, user_id=current_user.id, code=body.code, status="queued")
    db.add(submission)
    db.commit()
    db.refresh(submission)

    # judge0 can take a few seconds, poll GET /api/submissions/{id}/ for the result
    background_tasks.add_task(grade_submission, submission.id)
    return submission_response(submission)


@router.get("/submissions/{submission_id}/", response_model=SubmissionResponse)
def read_submission(
    submission_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    submission = get_user_submission(db, current_user, submission_id)
    if not submission:
        raise HTTPException(status_code=404, detail="Submission not found")
    return submission_response(submission)


@router.get("/problems/{problem_id}/submissions/", response_model=list[SubmissionResponse])
def read_problem_submissions(
    problem_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    problem = get_user_problem(db, current_user, problem_id)
    if not problem:
        raise HTTPException(status_code=404, detail="Problem not found")

    submissions = db.query(Submission).filter(
        Submission.problem_id == problem.id,
        Submission.user_id == current_user.id
    ).order_by(Submission.id.desc()).all()
    return [submission_response(s) for s in submissions]
