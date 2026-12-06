from datetime import datetime
from sqlalchemy import Column, Integer, String, Text, Float, DateTime, ForeignKey
from auth.database import Base


class Problem(Base):
    __tablename__ = "problems"

    id = Column(Integer, primary_key=True, index=True)
    scan_id = Column(Integer, ForeignKey("scans.id"), index=True)
    finding_id = Column(Integer, ForeignKey("findings.id"), unique=True, index=True)

    title = Column(String(255))
    statement = Column(Text)
    function_name = Column(String(255))
    starter_code = Column(Text)
    example_test = Column(Text)
    skill_id = Column(String(50), nullable=True)
    difficulty = Column(String(10))

    # hidden from the student, never returned by the api
    test_code = Column(Text)
    test_names = Column(Text)  # json list, only the tests the reference solution passed in judge0
    reference_solution = Column(Text)

    model = Column(String(50))
    created_at = Column(DateTime, default=datetime.utcnow)


class Submission(Base):
    __tablename__ = "submissions"

    id = Column(Integer, primary_key=True, index=True)
    problem_id = Column(Integer, ForeignKey("problems.id"), index=True)
    user_id = Column(Integer, ForeignKey("users.id"), index=True)
    code = Column(Text)

    # queued -> running -> passed / failed / error
    status = Column(String(20), default="queued")
    passed = Column(Integer, nullable=True)
    total = Column(Integer, nullable=True)
    results = Column(Text, nullable=True)  # json list of {name, passed, error}
    judge0_status = Column(String(100), nullable=True)
    stderr = Column(Text, nullable=True)
    time = Column(Float, nullable=True)  # seconds
    memory = Column(Integer, nullable=True)  # KB

    created_at = Column(DateTime, default=datetime.utcnow)
    finished_at = Column(DateTime, nullable=True)
