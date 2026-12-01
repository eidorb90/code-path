from pydantic import BaseModel
from Queue import GitRepoQueue
import asyncio
import subprocess
import traceback
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor


BASE_REPO_DIR = "uploads/repos"

class GitRepoJob(BaseModel):
    user: str
    repo_link: str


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
                username = current_repo_job.user
                repo_url = current_repo_job.repo_link
                destination = Path(f"{BASE_REPO_DIR}/{username}/{repo_url}")


                try:
                    subprocess.run(
                        ["git", "clone", repo_url, str(destination)],
                        check=True,
                        text=True,
                        capture_output=True,
                    )
                    print(f"Cloned successfully into {destination}")
                except subprocess.CalledProcessError as e:
                    print(f"Clone failed: {e.stderr}")

        except asyncio.CancelledError:
            print("Worker Loop stopped")