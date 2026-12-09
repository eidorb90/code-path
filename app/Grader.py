import json
import secrets

from pydantic import BaseModel

from Judge0Client import Judge0Client, STATUS_ACCEPTED, STATUS_TIME_LIMIT

MAX_OUTPUT_KEPT = 2000  # characters of stderr we keep for the student

# runs after the student's code + the hidden tests in the same file.
# the marker has a random part so student code can't just print a fake "all passed" line
RUNNER = '''

# ============== codepath test runner ==========
import json as __cp_json
__cp_results = []
for __cp_name in {names!r}:
    try:
        globals()[__cp_name]()
        __cp_results.append({{"name": __cp_name, "passed": True, "error": None}})
    except AssertionError as __cp_e:
        __cp_results.append({{"name": __cp_name, "passed": False, "error": ("AssertionError: " + str(__cp_e))[:300]}})
    except Exception as __cp_e:
        __cp_results.append({{"name": __cp_name, "passed": False, "error": (type(__cp_e).__name__ + ": " + str(__cp_e))[:300]}})
print("{marker}" + __cp_json.dumps(__cp_results))
'''


class TestResult(BaseModel):
    name: str
    passed: bool
    error: str | None = None


class GradeResult(BaseModel):
    status: str  # passed / failed / error
    passed: int
    total: int
    results: list[TestResult]
    judge0_status: str
    stderr: str = ""
    time: float | None = None
    memory: int | None = None


class Grader:
    judge0 = None

    def __init__(self, judge0: Judge0Client | None = None):
        self.judge0 = judge0 or Judge0Client()

    def build_program(self, code, test_code, test_names, marker):
        program = f"{code}\n\n\n{test_code}\n{RUNNER.format(names=list(test_names), marker=marker)}"
        # judge0 runs python 3.8, this lets newer type hints like int | None and list[str] still run.
        # it has to be the first line, so skip it if the student already has their own __future__ import
        if "from __future__" in program:
            return program
        return f"from __future__ import annotations\n{program}"

    def grade(self, code: str, test_code: str, test_names: list[str]):
        marker = f"__CODEPATH_RESULTS_{secrets.token_hex(8)}__"
        result = self.judge0.run(self.build_program(code, test_code, test_names, marker))

        test_results = self.parse_results(result.stdout, marker)
        if test_results is None:
            # the program died before the runner printed anything (syntax error, timeout, crash)
            if result.status_id == STATUS_TIME_LIMIT:
                reason = "Time limit exceeded"
            elif result.status_id == STATUS_ACCEPTED:
                reason = "Your code stopped before the tests ran, remove any exit() / sys.exit() calls"
            else:
                reason = result.status
            test_results = [TestResult(name=name, passed=False, error=reason) for name in test_names]
            status = "error"
        else:
            all_passed = all(t.passed for t in test_results) and result.status_id == STATUS_ACCEPTED
            status = "passed" if all_passed else "failed"

        return GradeResult(
            status=status,
            passed=sum(1 for t in test_results if t.passed),
            total=len(test_names),
            results=test_results,
            judge0_status=result.status,
            stderr=(result.stderr or result.compile_output or result.message)[:MAX_OUTPUT_KEPT],
            time=result.time,
            memory=result.memory,
        )

    def parse_results(self, stdout, marker):
        for line in reversed(stdout.splitlines()):
            if line.startswith(marker):
                try:
                    return [TestResult(**r) for r in json.loads(line[len(marker):])]
                except (ValueError, TypeError):
                    return None
        return None
