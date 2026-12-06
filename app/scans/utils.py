from urllib.parse import urlparse
from sqlalchemy.orm import Session
from users.models import User
from .models import Repo, Scan, Finding, Explanation
from .schemas import TopFindingResponse, ExplanationResponse, DeltaResponse, ChangedFindingResponse
from ScanComparer import ScanComparer


def parse_github_url(repo_url: str):
    # returns (owner, name) or None if its not a real github repo url
    parsed = urlparse(repo_url.strip())
    if parsed.scheme != "https" or parsed.netloc != "github.com":
        return None

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        return None

    owner = parts[0]
    name = parts[1]
    if name.endswith(".git"):
        name = name[:-4]

    if not owner or not name:
        return None
    return owner, name


def create_scan(db: Session, user: User, owner: str, name: str):
    repo = db.query(Repo).filter(
        Repo.user_id == user.id,
        Repo.owner == owner,
        Repo.name == name
    ).first()

    if not repo:
        repo = Repo(
            user_id=user.id,
            owner=owner,
            name=name,
            url=f"https://github.com/{owner}/{name}"
        )
        db.add(repo)
        db.commit()
        db.refresh(repo)

    scan = Scan(repo_id=repo.id, status="queued")
    db.add(scan)
    db.commit()
    db.refresh(scan)
    return scan


def get_user_finding(db: Session, user: User, finding_id: int):
    # only return the finding if its scan belongs to this user
    return db.query(Finding).join(Scan, Finding.scan_id == Scan.id).join(Repo, Scan.repo_id == Repo.id).filter(
        Finding.id == finding_id,
        Repo.user_id == user.id
    ).first()


def with_explanations(db: Session, findings: list[Finding]):
    # one query for all the explanations instead of one per finding
    finding_ids = [f.id for f in findings]
    explanations = db.query(Explanation).filter(Explanation.finding_id.in_(finding_ids)).all()
    by_finding = {e.finding_id: e for e in explanations}

    results = []
    for finding in findings:
        result = TopFindingResponse.model_validate(finding)
        explanation = by_finding.get(finding.id)
        if explanation is not None:
            result.explanation = ExplanationResponse.model_validate(explanation)
        results.append(result)
    return results


def get_user_repo(db: Session, user: User, repo_id: int):
    return db.query(Repo).filter(Repo.id == repo_id, Repo.user_id == user.id).first()


def get_previous_scan(db: Session, scan: Scan):
    # the last finished scan of the same repo before this one
    # scans with no score are from before function scopes existed, comparing to them would be wrong
    return db.query(Scan).filter(
        Scan.repo_id == scan.repo_id,
        Scan.id < scan.id,
        Scan.status == "done",
        Scan.score.isnot(None)
    ).order_by(Scan.id.desc()).first()


def build_delta(db: Session, scan: Scan, previous: Scan | None):
    if previous is None:
        return DeltaResponse(scan_id=scan.id, score=scan.score)

    old_findings = db.query(Finding).filter(Finding.scan_id == previous.id).all()
    new_findings = db.query(Finding).filter(Finding.scan_id == scan.id).all()
    delta = ScanComparer(old_findings, new_findings).compare()

    score_change = None
    if scan.score is not None and previous.score is not None:
        score_change = scan.score - previous.score

    return DeltaResponse(
        scan_id=scan.id,
        previous_scan_id=previous.id,
        score=scan.score,
        previous_score=previous.score,
        score_change=score_change,
        fixed=[ChangedFindingResponse(**c.model_dump()) for c in delta.fixed],
        new=[ChangedFindingResponse(**c.model_dump()) for c in delta.new],
        still_open=[ChangedFindingResponse(**c.model_dump()) for c in delta.still_open],
    )


def get_user_scan(db: Session, user: User, scan_id: int):
    # only return the scan if it belongs to this user
    return db.query(Scan).join(Repo, Scan.repo_id == Repo.id).filter(
        Scan.id == scan_id,
        Repo.user_id == user.id
    ).first()
