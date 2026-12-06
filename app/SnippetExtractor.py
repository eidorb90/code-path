import ast
import re
from pathlib import Path

from Finding import Finding
from ProjectAnalyzer import SECRET_PATTERNS

MAX_SNIPPET_LINES = 80
WINDOW_BEFORE = 20
WINDOW_LINES = 60
TEST_SNIPPET_LINES = 60
README_SNIPPET_LINES = 60

# repo level findings that have no code to show (and .env would just leak the secrets)
NO_SNIPPET_RULES = {"readme_missing", "no_tests", "env_file_committed"}

# secret-ish name followed by = or : and a string, e.g. DB_PASSWORD = "...", "api_key": "...", token="..."
SECRET_ASSIGNMENT = re.compile(
    r"""([\w"']*(?:secret|password|passwd|pwd|api_?key|token|private_?key)[\w"']*\s*[:=]\s*[rbf]?)(['"])(.*?)\2""",
    re.IGNORECASE,
)


class SnippetExtractor:
    project_base = None
    test_imports = None

    def __init__(self, project_base, test_imports: dict):
        self.project_base = Path(project_base)
        self.test_imports = test_imports

    def add_snippets(self, findings: list[Finding]):
        # has to run before the clone gets deleted, the snippets are all we keep of the code
        for finding in findings:
            self.add_code_snippet(finding)
            self.add_test_snippet(finding)
        return findings


    # ============== Code Around The Finding ==========
    def add_code_snippet(self, finding: Finding):
        if finding.rule_id in NO_SNIPPET_RULES:
            return

        lines = self.read_lines(finding.file)
        if not lines:
            return

        if finding.rule_id.startswith("readme"):
            start, end = 1, min(len(lines), README_SNIPPET_LINES)
        else:
            start, end = self.find_window(lines, finding.line)

        finding.snippet = self.redact("\n".join(lines[start - 1:end]))
        finding.snippet_start = start
        finding.snippet_end = end

    def find_window(self, lines, line):
        # show the whole function the finding is in if it fits, otherwise the lines around it
        func = self.find_enclosing_function(lines, line)

        if func is not None:
            start = min([func.lineno] + [d.lineno for d in func.decorator_list])
            end = func.end_lineno
            if end - start + 1 <= MAX_SNIPPET_LINES:
                return start, end
            if line == func.lineno:
                # god functions point at the def line, show the top of it
                return start, start + MAX_SNIPPET_LINES - 1

        start = max(1, line - WINDOW_BEFORE)
        end = min(len(lines), start + WINDOW_LINES - 1)
        return start, end

    def find_enclosing_function(self, lines, line):
        try:
            tree = ast.parse("\n".join(lines))
        except SyntaxError:
            return None

        best = None
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            if node.lineno <= line <= node.end_lineno:
                # innermost function wins
                if best is None or node.lineno > best.lineno:
                    best = node
        return best


    # ============== Related Test File ==========
    def add_test_snippet(self, finding: Finding):
        path = Path(finding.file)
        if path.suffix != ".py":
            return
        # the finding is already in a test, no need to show another one
        if path.name.startswith("test_") or path.name.endswith("_test.py") or "tests" in path.parts:
            return

        test_files = self.test_imports.get(path.stem)
        if not test_files:
            return

        lines = self.read_lines(test_files[0])
        if not lines:
            return

        finding.test_file = test_files[0]
        finding.test_snippet = self.redact("\n".join(lines[:TEST_SNIPPET_LINES]))


    # ============== Helpers ==========
    def read_lines(self, rel_path):
        path = self.project_base / rel_path
        if not path.is_file():
            return []
        return path.read_text(encoding="utf-8", errors="ignore").splitlines()

    def redact(self, text):
        # snippets get sent to the AI later, never send it a real key
        for secret_name, pattern in SECRET_PATTERNS:
            text = pattern.sub("<REDACTED>", text)
        return SECRET_ASSIGNMENT.sub(r"\1\2<REDACTED>\2", text)
