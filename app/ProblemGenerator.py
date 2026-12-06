import ast
from typing import Literal

import httpx
from ollama import Client, ResponseError
from pydantic import BaseModel, ValidationError

from Finding import Finding
from FindingExplainer import OLLAMA_HOST, MODEL, REQUEST_TIMEOUT, clean_code
from Grader import Grader
from Judge0Client import Judge0Error

MIN_VALID_TESTS = 2
MAX_OUTPUT_TOKENS = 4096

# repo level findings have no function to turn into a problem
NO_PROBLEM_RULES = {"readme_missing", "readme_too_short", "readme_no_setup", "no_tests", "env_file_committed", "untested_module", "syntax_error"}

SYSTEM_PROMPT = """You turn a real flaw in a student's own Python code into a LeetCode-style practice problem.
The student will rewrite one function to fix the flaw, and hidden tests will grade their answer.

Fields:
- function_name: the function the student writes. Keep the name from their code.
- starter_code: their function made self-contained, with the flaw still in it. Drop imports of their other modules.
  Replace database / HTTP / framework objects with plain parameters (for example a db object passed in).
- statement: plain text, no markdown. Say it comes from their file, describe what the function must do, its exact
  signature, every input (including the exact methods available on any object passed in and what they return),
  what to return or raise, and one small example.
- reference_solution: the correct fixed version of the function, same signature as starter_code.
- test_code: 4 to 6 test functions named test_<something>, each using plain assert with a short message.
  Define any fake classes the tests need in test_code (for example a FakeDB that counts how many queries ran).
  Never define function_name inside test_code, the tests call the student's version.
  Every test must pass with reference_solution. At least one test must fail with starter_code, that is the test of the flaw.
- difficulty: easy, medium or hard.

Everything runs on Python 3.8 with only the standard library:
no list[int] / dict[str, int] type hints (use typing.List or no hints), no match statements,
no network, no files, no input(), no randomness or time based checks.
Never include passwords, keys or tokens, use obviously fake values like "test-key"."""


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
    def can_make_problem(finding: Finding):
        return finding.rule_id not in NO_PROBLEM_RULES and finding.snippet and finding.file.endswith(".py")

    def make_problem(self, finding: Finding):
        # returns a ValidProblem, or None if the model's problem didn't hold up in judge0
        problem = self.generate(finding)
        if problem is None:
            return None
        return self.validate(problem, finding)


    # ============== Generate ==========
    def generate(self, finding: Finding):
        try:
            response = self.client.chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": self.build_prompt(finding)},
                ],
                format=GeneratedProblem.model_json_schema(),
                # stops the model rambling forever on long functions, a problem is never this big
                options={"temperature": 0.2, "num_predict": MAX_OUTPUT_TOKENS},
            )
            problem = GeneratedProblem.model_validate_json(response.message.content)
        except ResponseError as e:
            print(f"Problem failed for {finding.rule_id} {finding.file}: ollama said {e.status_code} {e.error}")
            return None
        except (ConnectionError, httpx.TimeoutException):
            print(f"Problem failed for {finding.rule_id} {finding.file}: ollama unreachable or too slow")
            return None
        except ValidationError:
            print(f"Problem failed for {finding.rule_id} {finding.file}: model answer did not match the schema")
            return None

        problem.starter_code = clean_code(problem.starter_code)
        problem.reference_solution = clean_code(problem.reference_solution)
        problem.test_code = clean_code(problem.test_code)
        return problem

    def build_prompt(self, finding: Finding):
        return "\n".join([
            f"Flaw found by our scanner: {finding.rule_id}",
            f"Scanner message: {finding.message}",
            f"File: {finding.file}",
            f"Function: {finding.scope or 'module level code'}",
            f"\nTheir code (lines {finding.snippet_start}-{finding.snippet_end}):",
            f"```python\n{finding.snippet}\n```",
        ])


    # ============== Validate In Judge0 ==========
    def validate(self, problem: GeneratedProblem, finding: Finding):
        label = f"{finding.rule_id} {finding.file}"

        try:
            tree = ast.parse(problem.test_code)
        except SyntaxError:
            print(f"Problem rejected for {label}: test_code has a syntax error")
            return None

        test_funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")]
        defined = {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.ClassDef))}
        if problem.function_name in defined:
            print(f"Problem rejected for {label}: test_code defines {problem.function_name} itself")
            return None

        try:
            # the model's own answer has to pass its tests, drop the tests it gets wrong
            reference = self.grader.grade(problem.reference_solution, problem.test_code, [f.name for f in test_funcs])
            good_names = [r.name for r in reference.results if r.passed]
            if len(good_names) < MIN_VALID_TESTS:
                print(f"Problem rejected for {label}: reference solution only passed {len(good_names)} tests ({reference.judge0_status})")
                return None

            # and the student's original code has to fail at least one, otherwise there is nothing to fix
            starter = self.grader.grade(problem.starter_code, problem.test_code, good_names)
            if starter.status == "passed":
                print(f"Problem rejected for {label}: the original code already passes every test")
                return None

        except Judge0Error as e:
            print(f"Problem failed for {label}: {e}")
            return None

        example = next(f for f in test_funcs if f.name == good_names[0])
        print(f"Problem ready for {label}: {len(good_names)} tests, original code passes {starter.passed}")
        return ValidProblem(
            problem=problem,
            test_names=good_names,
            example_test=ast.get_source_segment(problem.test_code, example) or "",
        )
