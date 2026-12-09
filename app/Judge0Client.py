import base64
import binascii
import os

import httpx
import judge0
from judge0.errors import ClientResolutionError, PreviewClientLimitError
from pydantic import BaseModel

# where student code runs:
#   JUDGE0_URL set           -> our own judge0 server (bigman)
#   JUDGE0_RAPID_API_KEY set -> judge0's hosted service on rapidapi
#   neither                  -> judge0's free preview cloud (rate limited, not for production)
JUDGE0_URL = os.getenv("JUDGE0_URL", "")

# docker compose passes unset keys as "", the judge0 library would treat that as a real (empty) key
for key_name in ("JUDGE0_RAPID_API_KEY", "JUDGE0_ATD_API_KEY"):
    if os.environ.get(key_name) == "":
        del os.environ[key_name]

# limits for one run of student code
CPU_TIME_LIMIT = 5  # seconds
WALL_TIME_LIMIT = 10  # seconds
MEMORY_LIMIT = 128000  # KB

# judge0 1.13 only uses cgroups when these are off, and bigman is cgroup v2 (judge0 wants v1).
# with them on the limits are enforced per process instead, tested: timeouts, memory, forks, network all still blocked
PER_PROCESS_LIMITS = True

# judge0 status ids, same on every judge0 server
STATUS_ACCEPTED = 3
STATUS_TIME_LIMIT = 5


class Judge0Result(BaseModel):
    status_id: int
    status: str
    stdout: str = ""
    stderr: str = ""
    compile_output: str = ""
    message: str = ""
    time: float | None = None  # seconds
    memory: int | None = None  # KB


class Judge0Error(Exception):
    pass


def decode_message(message):
    # judge0 sends message base64 encoded like stdout, but the judge0 library only decodes stdout / stderr
    if not message:
        return ""
    try:
        return base64.b64decode(message, validate=True).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        return message


class Judge0Client:
    client = None

    def __init__(self):
        # None lets the judge0 library pick the hosted service from the env vars above
        self.client = judge0.Client(JUDGE0_URL) if JUDGE0_URL else None

    def run(self, source_code: str):
        try:
            submission = judge0.run(
                client=self.client,
                source_code=source_code,
                language=judge0.PYTHON,
                cpu_time_limit=CPU_TIME_LIMIT,
                wall_time_limit=WALL_TIME_LIMIT,
                memory_limit=MEMORY_LIMIT,
                enable_per_process_and_thread_time_limit=PER_PROCESS_LIMITS,
                enable_per_process_and_thread_memory_limit=PER_PROCESS_LIMITS,
            )
        except PreviewClientLimitError:
            raise Judge0Error("judge0 free preview limit reached, set JUDGE0_RAPID_API_KEY")
        except ClientResolutionError as e:
            raise Judge0Error(f"no judge0 server to use: {e}")
        except httpx.HTTPStatusError as e:
            raise Judge0Error(f"judge0 returned {e.response.status_code}")
        except httpx.HTTPError as e:
            raise Judge0Error(f"could not reach judge0: {type(e).__name__}")

        return Judge0Result(
            status_id=submission.status.value,
            status=submission.status.name.replace("_", " ").title(),
            stdout=submission.stdout or "",
            stderr=submission.stderr or "",
            compile_output=submission.compile_output or "",
            message=decode_message(submission.message),
            time=submission.time,
            memory=submission.memory,
        )
