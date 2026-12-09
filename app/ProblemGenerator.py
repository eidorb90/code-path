import ast
import sys
import textwrap
from typing import Literal

import httpx
from ollama import Client, ResponseError
from pydantic import BaseModel, ValidationError

from Finding import Finding
from ProjectAnalyzer import ProjectAnalyzer
from FindingExplainer import OLLAMA_HOST, MODEL, REQUEST_TIMEOUT, clean_code
from Grader import Grader
from Judge0Client import Judge0Error

MIN_VALID_TESTS = 2
MAX_OUTPUT_TOKENS = 4096
MAX_ATTEMPTS = 5  # the model gets the error back and can fix its problem this many times

# repo level findings have no function to turn into a problem
NO_PROBLEM_RULES = {"readme_missing", "readme_too_short", "readme_no_setup", "no_tests", "env_file_committed", "untested_module", "syntax_error"}
# a refactor keeps the same behavior, so there is never a test the original code fails, judge0 always rejected these
NO_PROBLEM_RULES |= {"god_function", "god_file"}

SYSTEM_PROMPT = """You turn a real flaw in a student's own Python code into a LeetCode-style practice problem.
The student will rewrite one function to fix the flaw, and hidden tests will grade their answer.

Do not copy their whole function. Write a SMALL version of it (under 30 lines) that keeps their function name,
their idea and the flaw, and drops everything that has nothing to do with the flaw.

Fields:
- function_name: the function the student writes. Keep the name from their code.
- starter_code: ONE top-level function (never a method, no self, no class around it) with the flaw still in it.
  It must run on its own: no imports of their modules, no helpers from their code. If it needs a helper or an
  exception class, define it inside the function or replace it with a parameter.
  Replace database / HTTP / framework objects with plain parameters (for example a db object passed in).
  If their code reads files, folders, the network or the terminal, the small version gets that data as a parameter
  instead (for example a list of (name, raw_bytes) pairs instead of reading a folder), and RETURNS its result
  instead of printing it or calling sys.exit.
  The code inside the try block must call something passed in as a parameter (a function or fake object),
  so the tests can make it raise. Keep the flaw in starter_code exactly as it is in their code.
- statement: plain text, no markdown. Say it comes from their file, describe what the function must do, its exact
  signature, every input (including the exact methods available on any object passed in and what they return),
  what to return or raise, and one small example.
- reference_solution: the correct fixed version of the function, same signature as starter_code, also one top-level function.
- test_code: 4 to 6 test functions named test_<something>, each using plain assert with a short message.
  Define any fake classes the tests need in test_code (for example a FakeDB that counts how many queries ran).
  Tests only call function_name with plain values and those fakes. Never use unittest.mock, patch, monkeypatching,
  sys.modules or importing the student's module, there is no module, everything is in one file.
  Never define function_name inside test_code, the tests call the student's version.
  Every test must pass with reference_solution. At least one test must fail with starter_code, that is the test of the flaw.
- difficulty: easy, medium or hard.

Everything runs on Python 3.8 with only the standard library:
leave out type hints, no match statements, no walrus operator,
no network, no files, no input(), no randomness or time based checks.
Never include passwords, keys or tokens, use obviously fake values like "test-key".

Example. Their code walked a folder, read each file and had a bare except around the decompress:
    def load_commits():
        commits = []
        for name in os.listdir(".git/objects"):
            with open(name, "rb") as f:
                try:
                    data = zlib.decompress(f.read())
                except:
                    continue
                commits.append(data)
        ...
A good small version gets the reading as a parameter so the tests control it:
starter_code:
    def load_commits(names, read_object):
        commits = []
        for name in names:
            try:
                data = read_object(name)
            except:
                continue
            commits.append(data)
        return commits
reference_solution: the same, but "except ValueError:" so only a bad object is skipped.
test_code:
    def test_skips_bad_object():
        def read(name):
            if name == "bad":
                raise ValueError("corrupt")
            return name.encode()
        assert load_commits(["a", "bad", "b"], read) == [b"a", b"b"], "a corrupt object is skipped"

    def test_ctrl_c_is_not_swallowed():
        def read(name):
            raise KeyboardInterrupt()
        try:
            load_commits(["a"], read)
        except KeyboardInterrupt:
            return
        assert False, "KeyboardInterrupt should reach the caller, a bare except hides it"""


# what the failing "test of the flaw" should check, models kept writing tests the original code passed
FLAW_TESTS = {
    "swallowed_error": "pass in a fake / function that raises inside the try block, then assert the function raises (or re-raises a clearer exception) instead of ignoring it or returning None",
    "bare_except": "pass in a fake / function that raises KeyboardInterrupt inside the try block, then assert the KeyboardInterrupt reaches the test instead of being caught",
    "n_plus_one": "use a FakeDB with exactly the methods the statement lists, it counts queries, and assert the query count stays the same (1 or 2) for 1 item and for 50 items",
    "hardcoded_secret": "set the value in os.environ inside the test and assert the function returns / uses that value, and assert the old hardcoded value is gone",
    "fake_test": "check the function's real result with specific asserts so an empty or always-true test would not be enough",
}


class GeneratedProblem(BaseModel):
    title: str
    statement: str
    function_name: str
    starter_code: str
    reference_solution: str
    test_code: str
    difficulty: Literal["easy", "medium", "hard"]


class ValidProblem(BaseModel):
    problem: GeneratedProblem
    test_names: list[str]
    example_test: str  # one test shown to the student, like the examples on leetcode


class ProblemGenerator:
    client = None
    grader = None

    def __init__(self, grader: Grader | None = None):
        self.client = Client(host=OLLAMA_HOST, timeout=REQUEST_TIMEOUT)
        self.grader = grader or Grader()

    @staticmethod
    def is_challenge_rule(finding: Finding):
        # the ranker uses this before snippets exist, so it only looks at the rule and the file
        return finding.rule_id not in NO_PROBLEM_RULES and finding.file.endswith(".py")

    @staticmethod
    def can_make_problem(finding: Finding):
        return ProblemGenerator.is_challenge_rule(finding) and bool(finding.snippet)

    def make_problem(self, finding: Finding):
        # returns a ValidProblem, or None if the model's problem never held up in judge0
        label = f"{finding.rule_id} {finding.file}"
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": self.build_prompt(finding)},
        ]

        for attempt in range(1, MAX_ATTEMPTS + 1):
            problem, answer = self.generate(finding, messages)
            if problem is None:
                return None

            valid, error = self.validate(problem, finding)
            if valid:
                return valid

            print(f"Problem attempt {attempt} rejected for {label}: {error}")
            if error.startswith("judge0 unavailable"):
                return None

            # show the model what went wrong and let it fix its own problem
            messages.append({"role": "assistant", "content": answer})
            messages.append({"role": "user", "content": f"That problem did not work: {error}\nFix it and send the whole problem again."})

        print(f"Problem gave up for {label} after {MAX_ATTEMPTS} attempts")
        return None


    # ============== Generate ==========
    def generate(self, finding: Finding, messages: list[dict]):
        # returns (problem, raw answer) so the answer can go back to the model on a retry
        try:
            response = self.client.chat(
                model=MODEL,
                messages=messages,
                format=GeneratedProblem.model_json_schema(),
                # stops the model rambling forever on long functions, a problem is never this big
                options={"temperature": 0.2, "num_predict": MAX_OUTPUT_TOKENS},
            )
            problem = GeneratedProblem.model_validate_json(response.message.content)
        except ResponseError as e:
            print(f"Problem failed for {finding.rule_id} {finding.file}: ollama said {e.status_code} {e.error}")
            return None, ""
        except (ConnectionError, httpx.TimeoutException):
            print(f"Problem failed for {finding.rule_id} {finding.file}: ollama unreachable or too slow")
            return None, ""
        except ValidationError:
            print(f"Problem failed for {finding.rule_id} {finding.file}: model answer did not match the schema")
            return None, ""

        problem.starter_code = textwrap.dedent(clean_code(problem.starter_code))
        problem.reference_solution = textwrap.dedent(clean_code(problem.reference_solution))
        problem.test_code = textwrap.dedent(clean_code(problem.test_code))
        return problem, response.message.content

    def build_prompt(self, finding: Finding):
        return "\n".join([
            f"Flaw found by our scanner: {finding.rule_id}",
            f"Scanner message: {finding.message}",
            f"File: {finding.file}",
            f"The test of the flaw should: {FLAW_TESTS.get(finding.rule_id, 'fail on the original code because of the flaw and pass once it is fixed')}",
            f"Function: {finding.scope or 'module level code'}",
            f"\nTheir code (lines {finding.snippet_start}-{finding.snippet_end}):",
            f"```python\n{textwrap.dedent(finding.snippet)}\n```",
        ])


    # ============== Validate In Judge0 ==========
    def check_code(self, problem: GeneratedProblem, finding: Finding):
        # cheap checks before spending judge0 runs, returns an error message or None
        for field in ("starter_code", "reference_solution", "test_code"):
            try:
                tree = ast.parse(getattr(problem, field), feature_version=(3, 8))
            except SyntaxError as e:
                return f"{field} has a syntax error on line {e.lineno}: {e.msg}"

            outside = self.non_stdlib_imports(tree)
            if outside:
                return f"{field} imports {', '.join(outside)}, judge0 only has the standard library, drop it"

            if field == "test_code":
                faked = self.fakes_globals(tree, getattr(problem, field))
                if faked:
                    return (f"test_code {faked}. Tests can't replace functions, there is no module. "
                            f"Change {problem.function_name} so what it reads or calls is passed in as a parameter, "
                            f"then pass a fake for it in the tests")

            if field == "test_code":
                continue
            top_functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
            if problem.function_name not in top_functions:
                return f"{field} must define {problem.function_name} as a top-level function (not a method, no class around it)"

        if not self.has_flaw(ast.parse(problem.starter_code), finding.rule_id):
            return f"starter_code lost the flaw, it has to keep the {finding.rule_id} from their code so the student can fix it"
        return None

    @staticmethod
    def non_stdlib_imports(tree):
        names = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                names |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                names.add(node.module.split(".")[0])
        return sorted(n for n in names if n not in sys.stdlib_module_names and n != "__future__")

    @staticmethod
    def fakes_globals(tree, source):
        # models love to monkeypatch open / os.listdir / their helpers, which never works in one judge0 file
        for node in ast.walk(tree):
            if isinstance(node, ast.Global):
                return f"uses global {', '.join(node.names)}"
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "setattr":
                return "uses setattr"
            if isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Attribute):
                        chain = ast.unparse(target)
                        if chain.split(".")[0] in ("os", "sys", "builtins", "zlib", "json", "time", "random", "subprocess"):
                            return f"replaces {chain}"
        for word in ("unittest.mock", "patch(", "monkeypatch", "sys.modules", "builtins"):
            if word in source:
                return f"uses {word.rstrip('(')}"
        return None

    @staticmethod
    def has_flaw(tree, rule_id):
        # the starter has to still contain the thing our scanner flagged, models kept fixing it for us
        handlers = [n for n in ast.walk(tree) if isinstance(n, ast.ExceptHandler)]
        if rule_id == "bare_except":
            return any(h.type is None for h in handlers)
        if rule_id == "swallowed_error":
            # same check the scanner uses, so "still has the flaw" means exactly what got flagged
            analyzer = ProjectAnalyzer(".")
            return any(h.type is not None and analyzer.is_swallowed(h.body) for h in handlers)
        return True

    def validate(self, problem: GeneratedProblem, finding: Finding):
        # returns (ValidProblem, None) or (None, the reason it was rejected)
        error = self.check_code(problem, finding)
        if error:
            return None, error

        tree = ast.parse(problem.test_code)
        test_funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
        defined = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        if problem.function_name in defined:
            return None, f"test_code defines {problem.function_name} itself, the tests have to call the student's version"
        if len(test_funcs) < MIN_VALID_TESTS:
            return None, f"test_code needs at least {MIN_VALID_TESTS} functions named test_something"

        try:
            # the model's own answer has to pass its tests, drop the tests it gets wrong
            reference = self.grader.grade(problem.reference_solution, problem.test_code, [f.name for f in test_funcs])
            good_names = [r.name for r in reference.results if r.passed]
            if len(good_names) < MIN_VALID_TESTS:
                return None, f"reference_solution only passed {len(good_names)} tests. {self.describe_failures(reference)}"

            # and the student's original code has to fail at least one, otherwise there is nothing to fix
            starter = self.grader.grade(problem.starter_code, problem.test_code, good_names)
            if starter.status == "passed":
                hint = FLAW_TESTS.get(finding.rule_id, "fail because of the flaw")
                return None, f"starter_code already passes every test. Add a test that would {hint}"

        except Judge0Error as e:
            return None, f"judge0 unavailable: {e}"

        example = next(f for f in test_funcs if f.name == good_names[0])
        print(f"Problem ready for {finding.rule_id} {finding.file}: {len(good_names)} tests, original code passes {starter.passed}")
        return ValidProblem(
            problem=problem,
            test_names=good_names,
            example_test=ast.get_source_segment(problem.test_code, example) or "",
        ), None

    def describe_failures(self, result):
        # the part of the judge0 output the model needs to fix its problem
        if result.status == "error":
            return f"The program crashed: {result.judge0_status}. {result.stderr[-500:]}"
        failed = [f"{r.name}: {r.error}" for r in result.results if not r.passed][:3]
        return "Failing tests: " + "; ".join(failed)
