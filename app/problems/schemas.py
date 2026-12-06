from datetime import datetime
from pydantic import BaseModel


class ProblemSummary(BaseModel):
    id: int
    finding_id: int
    title: str
    function_name: str
    skill_id: str | None = None
    difficulty: str
    solved: bool = False  # has this user passed it yet


class ProblemResponse(BaseModel):
    # never add test_code / test_names / reference_solution here, those are the hidden answers
    id: int
    scan_id: int
    finding_id: int
    title: str
    statement: str
    function_name: str
    starter_code: str
    example_test: str
    skill_id: str | None = None
    difficulty: str
    test_count: int
    solved: bool = False


class SubmissionCreate(BaseModel):
    code: str


class TestResultResponse(BaseModel):
    name: str
    passed: bool
    error: str | None = None


class SubmissionResponse(BaseModel):
    id: int
    problem_id: int
    status: str
    passed: int | None = None
    total: int | None = None
    results: list[TestResultResponse] = []
    judge0_status: str | None = None
    stderr: str | None = None
    time: float | None = None
    memory: int | None = None
    created_at: datetime
    finished_at: datetime | None = None
