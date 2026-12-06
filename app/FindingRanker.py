from Finding import Finding

SEVERITY_WEIGHT = {
    "high": 3,
    "medium": 2,
    "low": 1,
}

TOP_FINDINGS = 8
MAX_PER_RULE = 2  # so the top 8 isn't just 8 untested modules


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

        for i, finding in enumerate(top, start=1):
            finding.rank = i

        return top
