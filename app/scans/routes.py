from typing import Annotated
from fastapi import APIRouter, Depends, Form, HTTPException
from sqlalchemy import func
from sqlalchemy.orm import Session
from auth.dependencies import get_current_user, get_db
from users.models import User
from .models import Repo, Scan, Finding
from .schemas import ScanResponse, FindingResponse, TopFindingResponse, RepoResponse, DeltaResponse, ProgressPoint, ProgressResponse
from .utils import parse_github_url, create_scan, get_user_scan, get_user_finding, with_explanations
from .utils import get_user_repo, get_previous_scan, build_delta

from repo.routes import REPO_QUEUE
from Workers import GitRepoJob

router = APIRouter()


@router.post("/scans/", response_model=ScanResponse)
def start_scan(
    repo_url: Annotated[str, Form()],
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    parsed = parse_github_url(repo_url)
    if not parsed:
        raise HTTPException(status_code=400, detail="Please enter a valid GitHub URL.")

    owner, name = parsed
    scan = create_scan(db, current_user, owner, name)
    REPO_QUEUE.enqueue(GitRepoJob(scan_id=scan.id))
    return scan


@router.get("/scans/{scan_id}/", response_model=ScanResponse)
def read_scan(
    scan_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    scan = get_user_scan(db, current_user, scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    return scan


@router.get("/scans/{scan_id}/findings/", response_model=list[FindingResponse])
def read_scan_findings(
    scan_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    scan = get_user_scan(db, current_user, scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")

    return db.query(Finding).filter(Finding.scan_id == scan.id).order_by(Finding.file, Finding.line).all()


@router.get("/scans/{scan_id}/top/", response_model=list[TopFindingResponse])
def read_top_findings(
    scan_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    scan = get_user_scan(db, current_user, scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")

    top = db.query(Finding).filter(Finding.scan_id == scan.id, Finding.rank.isnot(None)).order_by(Finding.rank).all()
    return with_explanations(db, top)


@router.get("/findings/{finding_id}/", response_model=TopFindingResponse)
def read_finding(
    finding_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    finding = get_user_finding(db, current_user, finding_id)
    if not finding:
        raise HTTPException(status_code=404, detail="Finding not found")
    return with_explanations(db, [finding])[0]


@router.get("/scans/{scan_id}/delta/", response_model=DeltaResponse)
def read_scan_delta(
    scan_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db),
    against: int | None = None
):
    scan = get_user_scan(db, current_user, scan_id)
    if not scan:
        raise HTTPException(status_code=404, detail="Scan not found")
    if scan.status != "done":
        raise HTTPException(status_code=400, detail="Scan isn't finished yet")

    # compares to the scan before it, or ?against=<scan_id> to pick one
    if against is None:
        previous = get_previous_scan(db, scan)
    else:
        previous = get_user_scan(db, current_user, against)
        if not previous or previous.repo_id != scan.repo_id or previous.status != "done":
            raise HTTPException(status_code=400, detail="Can only compare to a finished scan of the same repo")
        if previous.score is None:
            raise HTTPException(status_code=400, detail="That scan is too old to compare, rescan the repo first")

    return build_delta(db, scan, previous)


@router.post("/repos/{repo_id}/rescan/", response_model=ScanResponse)
def rescan_repo(
    repo_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    repo = get_user_repo(db, current_user, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repo not found")

    scan = create_scan(db, current_user, repo.owner, repo.name)
    REPO_QUEUE.enqueue(GitRepoJob(scan_id=scan.id))
    return scan


@router.get("/repos/{repo_id}/progress/", response_model=ProgressResponse)
def read_repo_progress(
    repo_id: int,
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    repo = get_user_repo(db, current_user, repo_id)
    if not repo:
        raise HTTPException(status_code=404, detail="Repo not found")

    scans = db.query(Scan).filter(Scan.repo_id == repo.id, Scan.status == "done").order_by(Scan.id).all()

    # finding counts for every scan in one query
    counts = db.query(Finding.scan_id, Finding.severity, func.count(Finding.id)).filter(
        Finding.scan_id.in_([s.id for s in scans])
    ).group_by(Finding.scan_id, Finding.severity).all()

    totals = {}
    highs = {}
    for scan_id, severity, count in counts:
        totals[scan_id] = totals.get(scan_id, 0) + count
        if severity == "high":
            highs[scan_id] = count

    points = [ProgressPoint(
        scan_id=s.id,
        commit_sha=s.commit_sha,
        score=s.score,
        finished_at=s.finished_at,
        findings=totals.get(s.id, 0),
        high=highs.get(s.id, 0)
    ) for s in scans]

    return ProgressResponse(repo_id=repo.id, owner=repo.owner, name=repo.name, scans=points)


@router.get("/repos/", response_model=list[RepoResponse])
def read_repos(
    current_user: Annotated[User, Depends(get_current_user)],
    db: Session = Depends(get_db)
):
    repos = db.query(Repo).filter(Repo.user_id == current_user.id).all()

    # one query for all the scans instead of one per repo
    repo_ids = [repo.id for repo in repos]
    scans = db.query(Scan).filter(Scan.repo_id.in_(repo_ids)).order_by(Scan.id).all()
    latest_scans = {}
    for scan in scans:
        latest_scans[scan.repo_id] = scan  # ordered by id so the last one wins

    results = []
    for repo in repos:
        latest_scan = latest_scans.get(repo.id)
        results.append(RepoResponse(
            id=repo.id,
            owner=repo.owner,
            name=repo.name,
            url=repo.url,
            latest_scan=ScanResponse.model_validate(latest_scan) if latest_scan else None
        ))

    return results
