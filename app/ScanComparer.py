from pydantic import BaseModel


class ChangedFinding(BaseModel):
    rule_id: str
    file: str
    scope: str | None = None
    count: int  # how many of this rule in this file got fixed / added
    message: str  # one example message so the UI has something to show


class ScanDelta(BaseModel):
    fixed: list[ChangedFinding]
    new: list[ChangedFinding]
    still_open: list[ChangedFinding]


class ScanComparer:
    old_findings = None
    new_findings = None

    def __init__(self, old_findings, new_findings):
        # works on scanner Findings or database rows, anything with rule_id / file / message
        self.old_findings = old_findings
        self.new_findings = new_findings

    def group(self, findings):
        # line numbers move every time code is edited, so findings are matched on rule + file + function
        groups = {}
        for f in findings:
            groups.setdefault((f.rule_id, f.file, f.scope or ""), []).append(f)
        return groups

    def compare(self):
        old = self.group(self.old_findings)
        new = self.group(self.new_findings)

        fixed = []
        added = []
        still_open = []
        for key in sorted(set(old) | set(new)):
            old_list = old.get(key, [])
            new_list = new.get(key, [])
            rule_id, file, scope = key
            scope = scope or None

            # two secrets in config.py before and one after = one fixed, one still open
            if len(old_list) > len(new_list):
                fixed.append(ChangedFinding(rule_id=rule_id, file=file, scope=scope, count=len(old_list) - len(new_list), message=old_list[0].message))
            if len(new_list) > len(old_list):
                added.append(ChangedFinding(rule_id=rule_id, file=file, scope=scope, count=len(new_list) - len(old_list), message=new_list[0].message))
            if old_list and new_list:
                still_open.append(ChangedFinding(rule_id=rule_id, file=file, scope=scope, count=min(len(old_list), len(new_list)), message=new_list[0].message))

        return ScanDelta(fixed=fixed, new=added, still_open=still_open)
