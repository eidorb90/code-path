from Finding import Finding

# points taken off per finding, scaled by how sure the scanner is
SEVERITY_PENALTY = {
    "high": 8,
    "medium": 4,
    "low": 2,
}

# one rule can only take this much off, so 40 untested modules doesn't zero the score
MAX_PENALTY_PER_RULE = 20


class ScanScorer:
    findings = None

    def __init__(self, findings: list[Finding]):
        self.findings = findings

    def penalty_by_rule(self):
        penalties = {}
        for f in self.findings:
            penalty = SEVERITY_PENALTY.get(f.severity, 2) * f.confidence
            penalties[f.rule_id] = penalties.get(f.rule_id, 0) + penalty

        return {rule: min(total, MAX_PENALTY_PER_RULE) for rule, total in penalties.items()}

    def score(self):
        # 100 is a clean repo, it never goes below 0
        total = sum(self.penalty_by_rule().values())
        return max(0, round(100 - total))
