from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey, UniqueConstraint
from auth.database import Base


class Repo(Base):
    __tablename__ = "repos"
    __table_args__ = (UniqueConstraint("user_id", "owner", "name"),)

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    owner = Column(String(100))
    name = Column(String(100))
    url = Column(String(255))
    created_at = Column(DateTime, default=datetime.utcnow)


class Scan(Base):
    __tablename__ = "scans"

    id = Column(Integer, primary_key=True, index=True)
    repo_id = Column(Integer, ForeignKey("repos.id"), index=True)

    # queued -> cloning -> scanning -> explaining -> making_problems -> done / failed
    status = Column(String(20), default="queued")
    commit_sha = Column(String(40), nullable=True)
    error = Column(Text, nullable=True)

    # python files + their total lines
    file_count = Column(Integer, nullable=True)
    loc = Column(Integer, nullable=True)
    score = Column(Integer, nullable=True)  # 0-100, see ScanScorer

    created_at = Column(DateTime, default=datetime.utcnow)
    started_at = Column(DateTime, nullable=True)
    finished_at = Column(DateTime, nullable=True)


class Finding(Base):
    __tablename__ = "findings"

    id = Column(Integer, primary_key=True, index=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), index=True)
    rule_id = Column(String(50), index=True)
    file = Column(String(500))  # relative to the repo root
    line = Column(Integer)
    scope = Column(String(255), nullable=True)  # function the finding is in, used to match findings between scans
    message = Column(Text)
    confidence = Column(Float)
    severity = Column(String(10), default="medium")  # high / medium / low

    # only the top findings get these, they are what the AI will explain
    rank = Column(Integer, nullable=True, index=True)
    snippet = Column(Text, nullable=True)
    snippet_start = Column(Integer, nullable=True)
    snippet_end = Column(Integer, nullable=True)
    test_file = Column(String(500), nullable=True)
    test_snippet = Column(Text, nullable=True)


class Explanation(Base):
    __tablename__ = "explanations"

    id = Column(Integer, primary_key=True, index=True)
    finding_id = Column(Integer, ForeignKey("findings.id"), unique=True, index=True)

    title = Column(String(255))
    what_is_wrong = Column(Text)
    why_it_matters = Column(Text)
    fix_outline = Column(Text)
    suggested_patch = Column(Text, nullable=True)
    skill_id = Column(String(50), index=True)
    exercise_prompt = Column(Text)
    confidence = Column(Float)
    label = Column(String(20))  # "confirmed" or "possible" (confidence under 0.6)

    model = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)
