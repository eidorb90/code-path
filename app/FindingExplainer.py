import os
import re
from typing import Literal
from concurrent.futures import ThreadPoolExecutor

import httpx
from ollama import Client, ResponseError
from pydantic import BaseModel, ValidationError

from Finding import Finding

# runs on our own ollama box over tailscale, so student code never leaves our machines
OLLAMA_HOST = os.getenv("OLLAMA_HOST", "http://bigman.tailc9dd83.ts.net:11434")
MODEL = os.getenv("OLLAMA_MODEL", "qwen3-coder:latest")
REQUEST_TIMEOUT = 300  # seconds, a 30B model on one GPU can be slow
MAX_PARALLEL_CALLS = 2  # ollama queues the rest anyway
POSSIBLE_UNDER = 0.6  # below this the finding is shown as "possible" instead of "confirmed"
MAX_REPO_FILES_LISTED = 40
LINE_NUMBER = re.compile(r"^\s*\d+ \| ?")  # the "  12 | " prefix we add in number_lines

SKILL_IDS = Literal[
    "error_handling",
    "secrets_management",
    "testing",
    "query_optimization",
    "function_design",
    "code_organization",
    "documentation",
]

SYSTEM_PROMPT = """You are a senior software engineer mentoring a student or junior developer on code they wrote themselves.

A static scanner already flagged one issue in their repo. Your job is to check it and explain it in the context of their actual code, like a code review from a senior teammate, not a linter message or a textbook.

Rules:
- Only talk about the flagged issue. Do not review anything else in the code.
- Point at specific line numbers from the code you are shown. Never invent code, files or functions that are not shown.
- If the flag looks like a false positive, or the code is clearly doing it on purpose for a good reason, say so and give a confidence below 0.6.
- Assume a second year CS student. Explain jargon in a few words the first time you use it.
- Keep every field short: 2 to 4 sentences, no headings or bullet lists.
- why_it_matters should be about what goes wrong on a real team or in production, not "best practice".
- The project is written in Python. Every fix, command and example must be Python (pip, pytest, etc).
- suggested_patch: only the replacement code for the lines involved, as plain text. No markdown code fences and no line numbers. Use an empty string if the fix is not code, like a missing README or no tests at all.
- exercise_prompt: a 20 minute exercise where the student changes their own file. Name the file and function they should work on.
- Never repeat a password, key or token value. Values shown as <REDACTED> were hidden by us before you saw the code, do not mention the redaction.
- confidence is how sure you are that this is a real problem worth the student's time, from 0.0 to 1.0."""


class AIExplanation(BaseModel):
    title: str
    what_is_wrong: str
    why_it_matters: str
    fix_outline: str
    suggested_patch: str
    skill_id: SKILL_IDS
    exercise_prompt: str
    confidence: float


class FindingExplainer:
    client = None

    def __init__(self):
        self.client = Client(host=OLLAMA_HOST, timeout=REQUEST_TIMEOUT)

    @staticmethod
    def is_enabled():
        # set OLLAMA_HOST to an empty string to turn the AI step off
        return bool(OLLAMA_HOST)

    def explain_all(self, findings: list[Finding], repo_files: list[str]):
        # returns {rank: AIExplanation}, findings that failed are just left out
        with ThreadPoolExecutor(max_workers=MAX_PARALLEL_CALLS) as pool:
            results = pool.map(lambda f: (f.rank, self.explain(f, repo_files)), findings)

        return {rank: explanation for rank, explanation in results if explanation is not None}

    def explain(self, finding: Finding, repo_files: list[str]):
        try:
            response = self.client.chat(
                model=MODEL,
                messages=[
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": self.build_prompt(finding, repo_files)},
                ],
                # ollama forces the answer to match this JSON schema
                format=AIExplanation.model_json_schema(),
                options={"temperature": 0.2},
            )
            explanation = AIExplanation.model_validate_json(response.message.content)

        except ResponseError as e:
            print(f"Explain failed for {finding.rule_id} {finding.file}: ollama said {e.status_code} {e.error}")
            return None
        except ConnectionError:
            print(f"Explain failed for {finding.rule_id} {finding.file}: could not reach ollama at {OLLAMA_HOST}")
            return None
        except httpx.TimeoutException:
            print(f"Explain failed for {finding.rule_id} {finding.file}: ollama took longer than {REQUEST_TIMEOUT}s")
            return None
        except ValidationError:
            print(f"Explain failed for {finding.rule_id} {finding.file}: model answer did not match the schema")
            return None

        explanation.confidence = max(0.0, min(1.0, explanation.confidence))
        explanation.suggested_patch = self.clean_patch(explanation.suggested_patch)
        return explanation

    def clean_patch(self, patch):
        return clean_code(patch)

    def build_prompt(self, finding: Finding, repo_files: list[str]):
        parts = [
            f"Finding type: {finding.rule_id}",
            f"Scanner message: {finding.message}",
            f"Severity: {finding.severity}",
            "Language: Python",
            f"File: {finding.file}" + (f" (line {finding.line})" if finding.line else ""),
        ]

        if finding.snippet:
            language = "markdown" if finding.file.lower().endswith(".md") else "python"
            parts.append(f"\nCode from {finding.file}, lines {finding.snippet_start}-{finding.snippet_end}:")
            parts.append(f"```{language}\n{self.number_lines(finding.snippet, finding.snippet_start)}\n```")
        else:
            # repo level findings have no code, give the model the file list instead
            listed = repo_files[:MAX_REPO_FILES_LISTED]
            more = len(repo_files) - len(listed)
            parts.append("\nThis is a repo level finding, there is no single line of code to show.")
            parts.append("Python files in the repo:\n" + "\n".join(listed) + (f"\n...and {more} more" if more > 0 else ""))

        if finding.test_file:
            parts.append(f"\nRelated test file {finding.test_file} (first lines):")
            parts.append(f"```python\n{self.number_lines(finding.test_snippet, 1)}\n```")
        elif finding.snippet and finding.file.endswith(".py"):
            parts.append("\nNo test file imports this module.")

        return "\n".join(parts)

    def number_lines(self, text, start):
        lines = text.split("\n")
        return "\n".join(f"{start + i:>4} | {line}" for i, line in enumerate(lines))


def clean_code(code):
    # local models still like to wrap code in ``` fences and copy our line numbers, strip both
    lines = code.strip().split("\n")
    if lines and lines[0].startswith("```"):
        lines = lines[1:]
    if lines and lines[-1].strip() == "```":
        lines = lines[:-1]

    numbered = [line for line in lines if LINE_NUMBER.match(line)]
    if lines and len(numbered) == len(lines):
        lines = [LINE_NUMBER.sub("", line, count=1) for line in lines]

    return "\n".join(lines).strip("\n")


def label_for(confidence: float):
    return "possible" if confidence < POSSIBLE_UNDER else "confirmed"
