from pydantic import BaseModel
from Queue import GitRepoQueue
import asyncio
import subprocess
from pathlib import Path


BASE_REPO_DIR = "uploads/repos"

class GitRepoJob(BaseModel):
    user: str
    repo_link: str

async def GitRepoWorker(GitRepoQueue: GitRepoQueue):

    try:
        current_repo_job = GitRepoQueue.dequeue()
        if current_repo_job is not None and current_repo_job.isinstance(GitRepoJob):
            username = current_repo_job.user
            repo_url = current_repo_job.repo_link
            destination = Path(f"{BASE_REPO_DIR}/{username}/")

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