from pydantic import BaseModel
from Queue import GitRepoQueue
import asyncio
import json
import os
import shutil
import subprocess
import traceback
from datetime import datetime
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

from auth.database import SessionLocal
from scans.models import Repo, Scan, Explanation
from scans.models import Finding as FindingModel
from ProjectAnalyzer import ProjectAnalyzer, SKIP_DIRS
from FindingRanker import FindingRanker
from ScanScorer import ScanScorer
from SnippetExtractor import SnippetExtractor
from FindingExplainer import FindingExplainer, MODEL, label_for
from ProblemGenerator import ProblemGenerator
from problems.models import Problem, Submission


BASE_REPO_DIR = "uploads/repos"
CLONE_TIMEOUT = 60
MAX_FILES = 5000
MAX_PARALLEL_PROBLEMS = 2

class GitRepoJob(BaseModel):
    scan_id: int


class ScanFailed(Exception):
    pass


class GitRepoWorker:
    _repo_queue = None


    def __init__(self, repo_queue: GitRepoQueue) -> None:
        self._repo_queue = repo_queue
        self.executor = ThreadPoolExecutor(max_workers=1)


    async def work(self):
        try:
            while True:

                job = None
                if self._repo_queue is not None and not self._repo_queue.is_empty():
                    job = self._repo_queue.dequeue()
                    await self.process_job(job)

                else:
                    await asyncio.sleep(1)

        except asyncio.CancelledError:
            print("ScanWorker stopped")
            self.executor.shutdown(wait=False)
            raise
        except Exception as e:
            print(f"Worker crashed: {type(e).__name__}: {e}")
            traceback.print_exc()

    async def process_job(self, current_repo_job):
        try:
            if current_repo_job is not None:
                # clone + scan are blocking so they run on the executor thread
                loop = asyncio.get_running_loop()
                await loop.run_in_executor(self.executor, self.run_scan, current_repo_job.scan_id)

        except asyncio.CancelledError:
            print("Worker Loop stopped")
            raise
        except Exception as e:
            print(f"Job crashed: {type(e).__name__}: {e}")
            traceback.print_exc()


    # ============== Scan Pipeline ==========
    def run_scan(self, scan_id: int):
        db = SessionLocal()
        destination = None
        try:
            scan = db.query(Scan).filter(Scan.id == scan_id).first()
            if scan is None:
                print(f"Scan {scan_id} not found, skipping")
                return

            repo = db.query(Repo).filter(Repo.id == scan.repo_id).first()
            destination = Path(f"{BASE_REPO_DIR}/{repo.user_id}/{repo.owner}/{repo.name}/{scan.id}")

            try:
                # ---- clone ----
                self.set_status(db, scan, "cloning")
                scan.started_at = datetime.utcnow()
                db.commit()

                self.clone_repo(repo.url, destination)
                scan.commit_sha = self.get_commit_sha(destination)
                db.commit()

                # ---- scan ----
                self.set_status(db, scan, "scanning")
                self.check_repo_size(destination)

                pa, findings = self.analyze_repo(destination)
                self.save_findings(db, scan, findings)
                scan.file_count = pa.file_count
                scan.loc = pa.loc
                scan.score = ScanScorer(findings).score()

                self.run_ai_steps(db, scan, findings, pa.modules_with_code)

                scan.finished_at = datetime.utcnow()
                self.set_status(db, scan, "done")
                print(f"Scan {scan.id} done: {len(findings)} findings")

            except ScanFailed as e:
                self.fail_scan(db, scan, str(e))
            except Exception as e:
                traceback.print_exc()
                self.fail_scan(db, scan, f"Unexpected error: {type(e).__name__}")

        finally:
            db.close()
            # findings are saved, we dont need the code anymore
            if destination is not None and destination.exists():
                shutil.rmtree(destination, ignore_errors=True)


    def analyze_repo(self, destination: Path):
        pa = ProjectAnalyzer(destination)
        findings = pa.analyze_project()

        # rank + slice, the top findings keep a copy of their code since the clone gets deleted
        top = FindingRanker(findings).top()
        SnippetExtractor(destination, pa.test_imports).add_snippets(top)
        return pa, findings


    def run_ai_steps(self, db, scan, findings, repo_files):
        # ---- explain ----
        self.set_status(db, scan, "explaining")
        self.explain_findings(db, scan, findings, repo_files)

        # ---- leetcode style problems ----
        self.set_status(db, scan, "making_problems")
        self.build_problems(db, scan, findings)


    def explain_findings(self, db, scan, findings, repo_files):
        # the AI step is extra, if it breaks the scan still finishes with the scanner findings
        if not FindingExplainer.is_enabled():
            print(f"Scan {scan.id}: OLLAMA_HOST is empty, skipping explanations")
            return

        try:
            top = [f for f in findings if f.rank is not None]
            explanations = FindingExplainer().explain_all(top, repo_files)

            rows = db.query(FindingModel).filter(FindingModel.scan_id == scan.id, FindingModel.rank.isnot(None)).all()
            for row in rows:
                explanation = explanations.get(row.rank)
                if explanation is None:
                    continue

                db.add(Explanation(
                    finding_id=row.id,
                    title=explanation.title,
                    what_is_wrong=explanation.what_is_wrong,
                    why_it_matters=explanation.why_it_matters,
                    fix_outline=explanation.fix_outline,
                    suggested_patch=explanation.suggested_patch or None,
                    skill_id=explanation.skill_id,
                    exercise_prompt=explanation.exercise_prompt,
                    confidence=explanation.confidence,
                    label=label_for(explanation.confidence),
                    model=MODEL
                ))
            db.commit()
            print(f"Scan {scan.id}: explained {len(explanations)}/{len(top)} findings")

        except Exception as e:
            db.rollback()
            traceback.print_exc()
            print(f"Scan {scan.id}: explanations failed: {type(e).__name__}")


    def build_problems(self, db, scan, findings):
        # same as explanations, if this breaks the scan still finishes
        if not FindingExplainer.is_enabled():
            print(f"Scan {scan.id}: OLLAMA_HOST is empty, skipping problems")
            return

        try:
            eligible = []
            seen = set()
            for f in sorted([f for f in findings if f.rank is not None], key=lambda f: f.rank):
                # two bare excepts in the same function would just be the same challenge twice
                key = (f.rule_id, f.file, f.scope)
                if ProblemGenerator.can_make_problem(f) and key not in seen:
                    seen.add(key)
                    eligible.append(f)
            generator = ProblemGenerator()
            with ThreadPoolExecutor(max_workers=MAX_PARALLEL_PROBLEMS) as pool:
                made = list(pool.map(lambda f: (f.rank, generator.make_problem(f)), eligible))

            rows = db.query(FindingModel).filter(FindingModel.scan_id == scan.id, FindingModel.rank.isnot(None)).all()
            row_by_rank = {row.rank: row for row in rows}
            explanations = db.query(Explanation).filter(Explanation.finding_id.in_([r.id for r in rows])).all()
            skill_by_finding = {e.finding_id: e.skill_id for e in explanations}

            count = 0
            for rank, valid in made:
                if valid is None:
                    continue
                row = row_by_rank[rank]
                db.add(Problem(
                    scan_id=scan.id,
                    finding_id=row.id,
                    title=valid.problem.title,
                    statement=valid.problem.statement,
                    function_name=valid.problem.function_name,
                    starter_code=valid.problem.starter_code,
                    example_test=valid.example_test,
                    skill_id=skill_by_finding.get(row.id),
                    difficulty=valid.problem.difficulty,
                    test_code=valid.problem.test_code,
                    test_names=json.dumps(valid.test_names),
                    reference_solution=valid.problem.reference_solution,
                    model=MODEL
                ))
                count += 1
            db.commit()
            print(f"Scan {scan.id}: made {count}/{len(eligible)} problems")

        except Exception as e:
            db.rollback()
            traceback.print_exc()
            print(f"Scan {scan.id}: problems failed: {type(e).__name__}")


    def save_findings(self, db, scan, findings):
        for f in findings:
            db.add(FindingModel(
                scan_id=scan.id,
                rule_id=f.rule_id,
                file=f.file,
                line=f.line,
                scope=f.scope,
                message=f.message,
                confidence=f.confidence,
                severity=f.severity,
                rank=f.rank,
                snippet=f.snippet,
                snippet_start=f.snippet_start,
                snippet_end=f.snippet_end,
                test_file=f.test_file,
                test_snippet=f.test_snippet
            ))


    def clone_repo(self, repo_url: str, destination: Path):
        destination.parent.mkdir(parents=True, exist_ok=True)

        # stops git from hanging on a username prompt for private / missing repos
        env = os.environ.copy()
        env["GIT_TERMINAL_PROMPT"] = "0"

        try:
            subprocess.run(
                ["git", "clone", "--depth", "1", repo_url, str(destination)],
                check=True,
                text=True,
                capture_output=True,
                timeout=CLONE_TIMEOUT,
                env=env,
            )
            print(f"Cloned successfully into {destination}")
        except subprocess.TimeoutExpired:
            raise ScanFailed(f"Clone took longer than {CLONE_TIMEOUT} seconds")
        except subprocess.CalledProcessError as e:
            print(f"Clone failed: {e.stderr}")
            raise ScanFailed("Clone failed, the repo might be private or not exist")


    def get_commit_sha(self, destination: Path):
        result = subprocess.run(
            ["git", "-C", str(destination), "rev-parse", "HEAD"],
            check=True,
            text=True,
            capture_output=True,
        )
        return result.stdout.strip()


    def check_repo_size(self, destination: Path):
        count = 0
        for path in destination.rglob("*"):
            if any(part in SKIP_DIRS for part in path.relative_to(destination).parts):
                continue
            if path.is_file():
                count += 1
                if count > MAX_FILES:
                    raise ScanFailed(f"Repo has more than {MAX_FILES} files")


    def set_status(self, db, scan, status: str):
        scan.status = status
        db.commit()


    def fail_scan(self, db, scan, error: str):
        print(f"Scan {scan.id} failed: {error}")
        db.rollback()
        scan.error = error
        scan.finished_at = datetime.utcnow()
        self.set_status(db, scan, "failed")


# ============== Startup Cleanup ==========
def fail_stuck_scans():
    # the queue lives in memory so anything unfinished is lost on restart
    db = SessionLocal()
    try:
        stuck = db.query(Scan).filter(Scan.status.in_(["queued", "cloning", "scanning", "explaining", "making_problems"])).all()
        for scan in stuck:
            scan.status = "failed"
            scan.error = "Server restarted before the scan finished"
            scan.finished_at = datetime.utcnow()

        # same for answers that were being graded
        stuck_submissions = db.query(Submission).filter(Submission.status.in_(["queued", "running"])).all()
        for submission in stuck_submissions:
            submission.status = "error"
            submission.judge0_status = "Server restarted before grading finished, submit again"
            submission.finished_at = datetime.utcnow()

        db.commit()
        if stuck or stuck_submissions:
            print(f"Marked {len(stuck)} stuck scans and {len(stuck_submissions)} submissions as failed")
    finally:
        db.close()
