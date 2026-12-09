import json
from sqlalchemy.orm import Session
from users.models import User
from scans.models import Repo, Scan, Finding, Explanation
from problems.models import Problem, Submission
from problems.utils import get_solved_ids

SCAN_RUNNING = {"queued", "cloning", "scanning", "explaining", "making_problems"}


def get_latest_scan(db: Session, user: User):
    return db.query(Scan).join(Repo, Scan.repo_id == Repo.id).filter(
        Repo.user_id == user.id
    ).order_by(Scan.id.desc()).first()


def get_last_done_scan(db: Session, scan: Scan):
    # while a re-scan runs, the student keeps working on the last finished one
    return db.query(Scan).filter(
        Scan.repo_id == scan.repo_id,
        Scan.id < scan.id,
        Scan.status == "done"
    ).order_by(Scan.id.desc()).first()


def get_repo(db: Session, scan: Scan):
    return db.query(Repo).filter(Repo.id == scan.repo_id).first()


def count_problems(db: Session, scan: Scan):
    return db.query(Problem).filter(Problem.scan_id == scan.id).count()


def get_top_findings(db: Session, scan: Scan):
    # the ranked findings are the ones the student works through, in rank order
    return db.query(Finding).filter(
        Finding.scan_id == scan.id,
        Finding.rank.isnot(None)
    ).order_by(Finding.rank).all()


def get_explanation(db: Session, finding: Finding):
    return db.query(Explanation).filter(Explanation.finding_id == finding.id).first()


def get_problem(db: Session, finding: Finding):
    return db.query(Problem).filter(Problem.finding_id == finding.id).first()


def get_last_submission(db: Session, user: User, problem: Problem | None):
    if problem is None:
        return None
    return db.query(Submission).filter(
        Submission.problem_id == problem.id,
        Submission.user_id == user.id
    ).order_by(Submission.id.desc()).first()


def get_solved_findings(db: Session, user: User, findings: list[Finding]):
    # finding ids whose challenge this user has passed, one query for problems and one for submissions
    problems = db.query(Problem).filter(Problem.finding_id.in_([f.id for f in findings])).all()
    solved = get_solved_ids(db, user, [p.id for p in problems])
    return {p.finding_id for p in problems if p.id in solved}


def submission_results(submission: Submission):
    return json.loads(submission.results) if submission.results else []


def build_workspace(db: Session, user: User, finding: Finding):
    # everything the left panel and the editor need for one finding
    problem = get_problem(db, finding)
    submission = get_last_submission(db, user, problem)
    return {
        "finding": finding,
        "explanation": get_explanation(db, finding),
        "problem": problem,
        "test_count": len(json.loads(problem.test_names)) if problem else 0,
        "submission": submission,
        "results": submission_results(submission) if submission else [],
        "file_name": finding.file.split("/")[-1],
        "language": code_language(finding.file),
    }


def code_language(path: str):
    # the highlight.js language for a file, plaintext just shows it without colors
    if path.endswith(".py"):
        return "python"
    if path.endswith(".md"):
        return "markdown"
    return "plaintext"
