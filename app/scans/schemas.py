from datetime import datetime
from pydantic import BaseModel


class ScanResponse(BaseModel):
    id: int
    repo_id: int
    status: str
    commit_sha: str | None = None
    error: str | None = None
    file_count: int | None = None
    loc: int | None = None
    score: int | None = None
    created_at: datetime
    started_at: datetime | None = None
    finished_at: datetime | None = None

    class Config:
        from_attributes = True


class FindingResponse(BaseModel):
    id: int
    rule_id: str
    file: str
    line: int
    scope: str | None = None
    message: str
    confidence: float
    severity: str | None = None
    rank: int | None = None

    class Config:
        from_attributes = True


class ExplanationResponse(BaseModel):
    title: str
    what_is_wrong: str
    why_it_matters: str
    fix_outline: str
    suggested_patch: str | None = None
    skill_id: str
    exercise_prompt: str
    confidence: float
    label: str
    model: str

    class Config:
        from_attributes = True


class TopFindingResponse(FindingResponse):
    snippet: str | None = None
    snippet_start: int | None = None
    snippet_end: int | None = None
    test_file: str | None = None
    test_snippet: str | None = None
    explanation: ExplanationResponse | None = None


class RepoResponse(BaseModel):
    id: int
    owner: str
    name: str
    url: str
    latest_scan: ScanResponse | None = None


class ChangedFindingResponse(BaseModel):
    rule_id: str
    file: str
    scope: str | None = None
    count: int
    message: str


class DeltaResponse(BaseModel):
    scan_id: int
    previous_scan_id: int | None = None  # None on a repo's first scan, there is nothing to compare to
    score: int | None = None
    previous_score: int | None = None
    score_change: int | None = None
    fixed: list[ChangedFindingResponse] = []
    new: list[ChangedFindingResponse] = []
    still_open: list[ChangedFindingResponse] = []


class ProgressPoint(BaseModel):
    scan_id: int
    commit_sha: str | None = None
    score: int | None = None
    finished_at: datetime | None = None
    findings: int
    high: int


class ProgressResponse(BaseModel):
    repo_id: int
    owner: str
    name: str
    scans: list[ProgressPoint]
