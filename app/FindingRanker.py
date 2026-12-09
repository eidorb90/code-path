from Finding import Finding
from ProblemGenerator import ProblemGenerator

SEVERITY_WEIGHT = {
    "high": 3,
    "medium": 2,
    "low": 1,
}

TOP_FINDINGS = 8
MAX_PER_RULE = 2  # so the top 8 isn't just 8 untested modules

# after the top 8, this many more findings that can become challenges get ranked too,
# so a repo with 5 bare excepts gets more than 2 challenges out of them
EXTRA_CHALLENGES = 6
MAX_EXTRA_PER_RULE = 3


class FindingRanker:
    findings = None

    def __init__(self, findings: list[Finding]):
        self.findings = findings

    def score(self, finding: Finding):
        return SEVERITY_WEIGHT.get(finding.severity, 1) * finding.confidence

    def top(self, limit=TOP_FINDINGS):
        # highest score first, file + line just keeps the order the same every scan
        ranked = sorted(self.findings, key=lambda f: (-self.score(f), f.rule_id, f.file, f.line))

        top = []
        per_rule = {}
        for finding in ranked:
            if per_rule.get(finding.rule_id, 0) >= MAX_PER_RULE:
                continue

            per_rule[finding.rule_id] = per_rule.get(finding.rule_id, 0) + 1
            top.append(finding)
            if len(top) == limit:
                break

        top += self.extra_challenges(ranked, top)

        for i, finding in enumerate(top, start=1):
            finding.rank = i

        return top

    def extra_challenges(self, ranked, top):
        # same rule in the same function would just be the same challenge twice
        taken = {(f.rule_id, f.file, f.scope) for f in top}
        extra = []
        per_rule = {}
        for finding in ranked:
            if len(extra) == EXTRA_CHALLENGES:
                break
            key = (finding.rule_id, finding.file, finding.scope)
            if finding in top or key in taken or not ProblemGenerator.is_challenge_rule(finding):
                continue
            if per_rule.get(finding.rule_id, 0) >= MAX_EXTRA_PER_RULE:
                continue

            per_rule[finding.rule_id] = per_rule.get(finding.rule_id, 0) + 1
            taken.add(key)
            extra.append(finding)
        return extra
