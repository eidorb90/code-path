from pydantic import BaseModel
from Queue import GitRepoQueue
import asyncio

BASE_REPO_DIR = "uploads/repos"

class GitRepoJob(BaseModel):
    user: str
    repo_link: str

async def GitRepoWorker(GitRepoQueue: GitRepoQueue):

    try:
        current_repo_job = GitRepoQueue.dequeue()
        if current_repo_job is not None and current_repo_job.isinstance(GitRepoJob):
            username = current_repo_job.user
            repo_link = current_repo_job.repo_link






    except asyncio.CancelledError:
        print("Worker Loop stopped")