"""RuleAuditor: published agency figures checked against cited rules.

One job: evaluate an agency's published figures against a pack of
explicit rules, where every rule carries the public source it was
codified from and that source's effective date. A rule without a
citation cannot be loaded: the loader rejects it, because an uncited
rule is an opinion, and this module reports arithmetic outcomes, not
opinions.

The engine is a template: agency-agnostic code, with rule packs as
data under data/rule_packs/. The first pack codifies a small set of
Texas Department of State Health Services requirements from public
sources (Texas statutes and Sunset Advisory Commission materials).
The engine is rule-based: findings come only from the codified rules
and the imported figures. There is no learned or inferred component.

Each finding is one of:
- pass: the figure satisfies the rule's comparison;
- flag: the figure does not satisfy it;
- not-evaluable: the figure is absent from the figures file.
Not-evaluable is a reported outcome, never silently a pass.

Figures arrive by import, in this build's labeled-import discipline:
a flat JSON object of figure names to values, a two-column CSV
(figure, value), or a SpendingPublisher feed document, from which
total_expenditures, expenditure_count, and distinct_recipients are
derived. Every check output carries the figures' source label.
"""

import csv
import json
import os

COMPARISON_TYPES = ("threshold", "ratio", "presence")
OPERATORS = (">=", "<=", ">", "<", "==")


def _compare(value, operator, target):
    if operator == ">=":
        return value >= target
    if operator == "<=":
        return value <= target
    if operator == ">":
        return value > target
    if operator == "<":
        return value < target
    if operator == "==":
        return value == target
    raise ValueError("unknown operator %r" % operator)


def load_pack(path):
    """Load and validate one rule pack. Raises ValueError on any rule
    that is uncited, undated, duplicated, or malformed."""
    with open(path) as f:
        pack = json.load(f)
    for field in ("pack_id", "jurisdiction", "rules"):
        if field not in pack:
            raise ValueError("rule pack %s is missing %r"
                             % (path, field))
    seen_ids = set()
    seen_checks = set()
    for rule in pack["rules"]:
        rid = rule.get("id")
        if not rid:
            raise ValueError("a rule in pack %s has no id" % path)
        if rid in seen_ids:
            raise ValueError("duplicate rule id %s in pack %s"
                             % (rid, path))
        seen_ids.add(rid)
        if rule.get("check") in seen_checks:
            raise ValueError("duplicate check %r in pack %s: one rule "
                             "per check per pack"
                             % (rule.get("check"), path))
        seen_checks.add(rule.get("check"))
        for field in ("check", "requirement", "figure"):
            if not rule.get(field):
                raise ValueError("rule %s is missing %r" % (rid, field))
        if not (rule.get("citation") or "").strip():
            raise ValueError(
                "rule %s has no citation: uncited rules cannot be "
                "loaded" % rid)
        if not (rule.get("effective_date") or "").strip():
            raise ValueError(
                "rule %s has no effective date for its citation"
                % rid)
        comp = rule.get("comparison") or {}
        if comp.get("type") not in COMPARISON_TYPES:
            raise ValueError("rule %s has unknown comparison type %r"
                             % (rid, comp.get("type")))
        if comp["type"] in ("threshold", "ratio"):
            if comp.get("operator") not in OPERATORS:
                raise ValueError("rule %s has unknown operator %r"
                                 % (rid, comp.get("operator")))
            if not isinstance(comp.get("value"), (int, float)):
                raise ValueError("rule %s comparison value must be a "
                                 "number" % rid)
    return pack


def load_figures(path):
    """Load a figures file. Returns (figures dict, source label).

    Accepted shapes: a flat JSON object {figure: value}; a JSON object
    with a "figures" member; a SpendingPublisher feed document
    ({"records": [...]}), from which expenditure totals are derived;
    or a CSV with figure,value columns. Non-numeric values in a CSV
    raise ValueError: a figure that cannot be read is not a figure.
    """
    label = "figures imported from %s" % os.path.basename(path)
    if path.endswith(".csv"):
        figures = {}
        with open(path, newline="") as f:
            reader = csv.DictReader(f)
            if not reader.fieldnames or "figure" not in reader.fieldnames \
                    or "value" not in reader.fieldnames:
                raise ValueError("figures CSV must have figure,value "
                                 "columns")
            for row_no, row in enumerate(reader, start=2):
                name = (row.get("figure") or "").strip()
                raw = (row.get("value") or "").strip()
                if not name:
                    raise ValueError("row %d: empty figure name" % row_no)
                try:
                    figures[name] = float(raw)
                except ValueError:
                    raise ValueError("row %d: value %r for figure %s is "
                                     "not a number"
                                     % (row_no, raw, name))
        return figures, label
    with open(path) as f:
        doc = json.load(f)
    if isinstance(doc, dict) and "records" in doc:
        records = doc["records"]
        figures = {
            "total_expenditures": round(
                sum(float(r.get("amount") or 0) for r in records), 2),
            "expenditure_count": len(records),
            "distinct_recipients": len({r.get("recipient")
                                        for r in records}),
        }
        return figures, ("SpendingPublisher feed document: %s"
                         % doc.get("label", label))
    if isinstance(doc, dict) and "figures" in doc:
        return dict(doc["figures"]), doc.get("label", label)
    if isinstance(doc, dict):
        return dict(doc), doc.get("label", label)
    raise ValueError("unrecognized figures file shape in %s" % path)


def divergence(pack_a, pack_b):
    """Jurisdictional divergence report: where two packs state a rule
    for the same check with different comparison terms, list the pair
    side by side. Compares rule texts as codified, nothing more."""
    by_check_b = {r["check"]: r for r in pack_b["rules"]}
    out = []
    for ra in pack_a["rules"]:
        rb = by_check_b.get(ra["check"])
        if rb is None:
            continue
        ca, cb = ra["comparison"], rb["comparison"]
        terms_a = (ca.get("type"), ca.get("operator"), ca.get("value"),
                   ca.get("terms", ""))
        terms_b = (cb.get("type"), cb.get("operator"), cb.get("value"),
                   cb.get("terms", ""))
        if terms_a != terms_b:
            out.append({
                "check": ra["check"],
                "a": {"pack_id": pack_a["pack_id"],
                      "jurisdiction": pack_a["jurisdiction"],
                      "rule_id": ra["id"], "comparison": ca,
                      "citation": ra["citation"]},
                "b": {"pack_id": pack_b["pack_id"],
                      "jurisdiction": pack_b["jurisdiction"],
                      "rule_id": rb["id"], "comparison": cb,
                      "citation": rb["citation"]}})
    return out


class RuleAuditor:
    """Evaluates one loaded rule pack against imported figures."""

    def __init__(self, pack):
        self.pack = pack

    @classmethod
    def from_file(cls, path):
        return cls(load_pack(path))

    def check(self, figures):
        """One finding per rule: pass, flag, or not-evaluable. Each
        finding cites the rule id, the figure value it was checked
        against, and the rule's citation."""
        findings = []
        for rule in self.pack["rules"]:
            comp = rule["comparison"]
            figure = rule["figure"]
            finding = {
                "rule_id": rule["id"], "check": rule["check"],
                "requirement": rule["requirement"],
                "citation": rule["citation"],
                "effective_date": rule["effective_date"],
                "figure": figure, "figure_value": figures.get(figure),
                "comparison": comp}
            if figure not in figures:
                finding["status"] = "not-evaluable"
                finding["detail"] = ("figure %s absent from the "
                                      "figures file" % figure)
            elif comp["type"] == "presence":
                ok = bool(figures[figure])
                finding["status"] = "pass" if ok else "flag"
                finding["detail"] = (
                    "required item reported present"
                    if ok else
                    "required item reported absent or zero")
            else:
                ok = _compare(float(figures[figure]), comp["operator"],
                              float(comp["value"]))
                finding["status"] = "pass" if ok else "flag"
                finding["detail"] = ("%s = %s %s %s"
                                      % (figure, figures[figure],
                                         comp["operator"],
                                         comp["value"]))
            findings.append(finding)
        return findings

    def check_file(self, figures_path):
        figures, label = load_figures(figures_path)
        return self.check(figures), label
