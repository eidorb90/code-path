from pydantic import BaseModel


class Finding(BaseModel):
    rule_id: str
    file: str
    line: int
    message: str
    scope: str | None = None  # function the finding is in, line numbers move but names usually dont
    confidence: float = 0.9
    severity: str = "medium"  # high / medium / low

    # only filled in for the top findings, see FindingRanker + SnippetExtractor
    rank: int | None = None
    snippet: str | None = None
    snippet_start: int | None = None
    snippet_end: int | None = None
    test_file: str | None = None
    test_snippet: str | None = None
