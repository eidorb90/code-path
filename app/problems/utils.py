import json
import traceback
from datetime import datetime
from sqlalchemy.orm import Session
from users.models import User
from auth.database import SessionLocal
from scans.models import Repo, Scan
from Grader import Grader
from Judge0Client import Judge0Error
from .models import Problem, Submission
from .schemas import ProblemSummary, ProblemResponse, SubmissionResponse, TestResultResponse


def get_user_problem(db: Session, user: User, problem_id: int):
    # only return the problem if it came from this user's repo
    return db.query(Problem).join(Scan, Problem.scan_id == Scan.id).join(Repo, Scan.repo_id == Repo.id).filter(
        Problem.id == problem_id,
        Repo.user_id == user.id
    ).first()


def get_user_submission(db: Session, user: User, submission_id: int):
    return db.query(Submission).filter(Submission.id == submission_id, Submission.user_id == user.id).first()


def get_solved_ids(db: Session, user: User, problem_ids: list[int]):
    rows = db.query(Submission.problem_id).filter(
        Submission.user_id == user.id,
        Submission.problem_id.in_(problem_ids),
        Submission.status == "passed"
    ).distinct().all()
    return {row[0] for row in rows}


def to_summary(problem: Problem, solved: bool):
    return ProblemSummary(
        id=problem.id,
        finding_id=problem.finding_id,
        title=problem.title,
        function_name=problem.function_name,
        skill_id=problem.skill_id,
        difficulty=problem.difficulty,
        solved=solved
    )


def to_response(problem: Problem, solved: bool):
    return ProblemResponse(
        id=problem.id,
        scan_id=problem.scan_id,
        finding_id=problem.finding_id,
        title=problem.title,
        statement=problem.statement,
        function_name=problem.function_name,
        starter_code=problem.starter_code,
        example_test=problem.example_test,
        skill_id=problem.skill_id,
        difficulty=problem.difficulty,
        test_count=len(json.loads(problem.test_names)),
        solved=solved
    )


def submission_response(submission: Submission):
    results = json.loads(submission.results) if submission.results else []
    return SubmissionResponse(
        id=submission.id,
        problem_id=submission.problem_id,
        status=submission.status,
        passed=submission.passed,
        total=submission.total,
        results=[TestResultResponse(**r) for r in results],
        judge0_status=submission.judge0_status,
        stderr=submission.stderr,
        time=submission.time,
        memory=submission.memory,
        created_at=submission.created_at,
        finished_at=submission.finished_at
    )


# ============== Grading ==========
def grade_submission(submission_id: int):
    # runs as a background task after the submit request returns, so it opens its own session
    db = SessionLocal()
    try:
        submission = db.query(Submission).filter(Submission.id == submission_id).first()
        problem = db.query(Problem).filter(Problem.id == submission.problem_id).first()
        submission.status = "running"
        db.commit()

        try:
            result = Grader().grade(submission.code, problem.test_code, json.loads(problem.test_names))
            submission.status = result.status
            submission.passed = result.passed
            submission.total = result.total
            submission.results = json.dumps([r.model_dump() for r in result.results])
            submission.judge0_status = result.judge0_status
            submission.stderr = result.stderr or None
            submission.time = result.time
            submission.memory = result.memory
        except Judge0Error as e:
            print(f"Submission {submission_id} could not be graded: {e}")
            submission.status = "error"
            submission.judge0_status = "Grader unavailable, try again in a minute"

        submission.finished_at = datetime.utcnow()
        db.commit()
        print(f"Submission {submission_id}: {submission.status} {submission.passed}/{submission.total}")

    except Exception as e:
        traceback.print_exc()
        print(f"Submission {submission_id} crashed: {type(e).__name__}")
    finally:
        db.close()
