from sqlalchemy import func, distinct
from sqlalchemy.orm import Session
from users.models import User
from scans.models import Repo, Scan, Finding, Explanation
from scans.utils import get_user_scan
from problems.models import Problem, Submission
from problems.utils import get_solved_ids
from practice.utils import SCAN_RUNNING, get_last_done_scan, get_top_findings, get_solved_findings

SEVERITIES = ("high", "medium", "low")


def get_report_scan(db: Session, user: User, scan_id: int | None):
    # the scan picked in the dropdown, or the user's newest one
    if scan_id:
        return get_user_scan(db, user, scan_id)
    return db.query(Scan).join(Repo, Scan.repo_id == Repo.id).filter(
        Repo.user_id == user.id
    ).order_by(Scan.id.desc()).first()


def build_report(db: Session, user: User, scan_id: int | None, severity: str):
    scan = get_report_scan(db, user, scan_id)

    running_scan = None
    if scan and not scan_id and scan.status in SCAN_RUNNING:
        previous = get_last_done_scan(db, scan)
        if previous:
            running_scan, scan = scan, previous

    report = {
        "running_scan": running_scan,
        "scans": [],
        "selected_repo": None,
        "selected_scan": scan,
        "findings": [],
        "explanations": {},
        "severity_counts": {s: 0 for s in SEVERITIES},
        "total_findings": 0,
        "severity": severity if severity in SEVERITIES else "all",
    }
    if scan is None:
        return report

    report["selected_repo"] = db.query(Repo).filter(Repo.id == scan.repo_id).first()
    report["scans"] = db.query(Scan).filter(Scan.repo_id == scan.repo_id).order_by(Scan.id.desc()).all()

    # ranked findings first (the ones with explanations + challenges), then everything else by severity
    findings = db.query(Finding).filter(Finding.scan_id == scan.id).all()
    findings.sort(key=lambda f: (f.rank is None, f.rank or 0, SEVERITIES.index(f.severity) if f.severity in SEVERITIES else 1))

    for finding in findings:
        report["severity_counts"][finding.severity or "medium"] += 1
    report["total_findings"] = len(findings)

    if report["severity"] != "all":
        findings = [f for f in findings if (f.severity or "medium") == report["severity"]]
    report["findings"] = findings

    explanations = db.query(Explanation).filter(Explanation.finding_id.in_([f.id for f in findings])).all()
    report["explanations"] = {e.finding_id: e for e in explanations}
    return report


# ============== Dashboard ==========
def build_dashboard(db: Session, user: User):
    scan = get_report_scan(db, user, None)
    dashboard = {
        "repo_count": db.query(Repo).filter(Repo.user_id == user.id).count(),
        "solved_count": db.query(func.count(distinct(Submission.problem_id))).filter(
            Submission.user_id == user.id,
            Submission.status == "passed"
        ).scalar() or 0,
        "scan": scan,
        "repo": None,
        "done_scan": None,
        "findings": [],
        "solved": set(),
        "open_count": 0,
        "problem_count": 0,
        "problems_solved": 0,
    }
    if scan is None:
        return dashboard

    dashboard["repo"] = db.query(Repo).filter(Repo.id == scan.repo_id).first()

    # the newest finished scan of the current repo, the one practice + report show
    done_scan = scan if scan.status == "done" else db.query(Scan).filter(
        Scan.repo_id == scan.repo_id,
        Scan.status == "done"
    ).order_by(Scan.id.desc()).first()
    if done_scan is None:
        return dashboard

    findings = get_top_findings(db, done_scan)
    solved = get_solved_findings(db, user, findings)
    problems = db.query(Problem).filter(Problem.scan_id == done_scan.id).all()

    dashboard["done_scan"] = done_scan
    dashboard["findings"] = findings
    dashboard["solved"] = solved
    dashboard["open_count"] = len([f for f in findings if f.id not in solved])
    dashboard["problem_count"] = len(problems)
    dashboard["problems_solved"] = len(get_solved_ids(db, user, [p.id for p in problems]))
    return dashboard
