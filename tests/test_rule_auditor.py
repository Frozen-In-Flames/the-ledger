import io
import json
import os
import shutil
import tempfile
import unittest
from contextlib import redirect_stdout

import ledger_cli
from rule_auditor import (RuleAuditor, load_pack, load_figures,
                          divergence)

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DSHS_PACK = os.path.join(REPO, "data", "rule_packs", "texas-dshs.json")
RUSP_PACK = os.path.join(REPO, "data", "rule_packs", "us-rusp.json")
DEMO_FIGURES = os.path.join(REPO, "data", "samples",
                            "dshs_demo_figures.json")


def make_pack(rules, pack_id="fixture", jurisdiction="Fixtureland"):
    return {"pack_id": pack_id, "jurisdiction": jurisdiction,
            "agency": "Fixture Agency", "rules": rules}


def rule(rid, check, figure, comp, citation="Fixture Code Sec. 1.001",
         effective="2020-01-01"):
    return {"id": rid, "check": check, "requirement": "fixture rule",
            "citation": citation, "effective_date": effective,
            "figure": figure, "comparison": comp}


# Hand-computed fixture: 80 >= 50 passes, 0.40 >= 0.90 flags,
# presence figure 1 passes.
FIXTURE_RULES = [
    rule("FX-001", "budget_floor", "budget_total",
         {"type": "threshold", "operator": ">=", "value": 50}),
    rule("FX-002", "timely_rate", "timely_pct",
         {"type": "ratio", "operator": ">=", "value": 0.90}),
    rule("FX-003", "report_filed", "report_filed",
         {"type": "presence"}),
    rule("FX-004", "missing_figure", "not_in_file",
         {"type": "threshold", "operator": ">=", "value": 1}),
]
FIXTURE_FIGURES = {"budget_total": 80, "timely_pct": 0.40,
                   "report_filed": 1}


class TestRuleAuditor(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def write_pack(self, pack, name="pack.json"):
        p = os.path.join(self.tmp, name)
        with open(p, "w") as f:
            json.dump(pack, f)
        return p

    def test_hand_computed_outcomes(self):
        a = RuleAuditor(make_pack(FIXTURE_RULES))
        findings = {f["rule_id"]: f for f in a.check(FIXTURE_FIGURES)}
        self.assertEqual(findings["FX-001"]["status"], "pass")
        self.assertEqual(findings["FX-002"]["status"], "flag")
        self.assertEqual(findings["FX-003"]["status"], "pass")
        self.assertEqual(findings["FX-004"]["status"], "not-evaluable")
        self.assertEqual(findings["FX-001"]["figure_value"], 80)
        self.assertIn("Fixture Code", findings["FX-001"]["citation"])

    def test_uncited_rule_rejected_at_load(self):
        bad = rule("FX-009", "x", "y", {"type": "presence"},
                   citation="")
        p = self.write_pack(make_pack([bad]))
        with self.assertRaises(ValueError) as ctx:
            load_pack(p)
        self.assertIn("no citation", str(ctx.exception))

    def test_undated_rule_rejected_at_load(self):
        bad = rule("FX-009", "x", "y", {"type": "presence"},
                   effective="")
        p = self.write_pack(make_pack([bad]))
        with self.assertRaises(ValueError):
            load_pack(p)

    def test_missing_figure_is_not_evaluable_never_pass(self):
        a = RuleAuditor(make_pack(FIXTURE_RULES))
        findings = {f["rule_id"]: f for f in a.check({})}
        for f in findings.values():
            self.assertEqual(f["status"], "not-evaluable")

    def test_presence_zero_flags(self):
        a = RuleAuditor(make_pack(FIXTURE_RULES))
        findings = {f["rule_id"]: f
                    for f in a.check({"report_filed": 0})}
        self.assertEqual(findings["FX-003"]["status"], "flag")

    def test_divergence_planted_difference_exactly_one(self):
        rules_a = [rule("A-1", "panel_size", "panel",
                        {"type": "threshold", "operator": ">=",
                         "value": 64}),
                   rule("A-2", "registry", "registry",
                        {"type": "presence"})]
        rules_b = [rule("B-1", "panel_size", "panel",
                        {"type": "threshold", "operator": ">=",
                         "value": 38}),
                   rule("B-2", "registry", "registry",
                        {"type": "presence"})]
        entries = divergence(make_pack(rules_a, "pa"),
                             make_pack(rules_b, "pb"))
        self.assertEqual(len(entries), 1)
        self.assertEqual(entries[0]["check"], "panel_size")
        self.assertEqual(entries[0]["a"]["comparison"]["value"], 64)
        self.assertEqual(entries[0]["b"]["comparison"]["value"], 38)

    def test_divergence_identical_packs_none(self):
        pack = make_pack(FIXTURE_RULES)
        self.assertEqual(divergence(pack, pack), [])

    def test_load_figures_csv(self):
        p = os.path.join(self.tmp, "figures.csv")
        with open(p, "w") as f:
            f.write("figure,value\nbudget_total,80\ntimely_pct,0.4\n")
        figures, label = load_figures(p)
        self.assertEqual(figures["budget_total"], 80.0)
        self.assertAlmostEqual(figures["timely_pct"], 0.4)

    def test_load_figures_csv_non_numeric_fails_loudly(self):
        p = os.path.join(self.tmp, "figures.csv")
        with open(p, "w") as f:
            f.write("figure,value\nbudget_total,lots\n")
        with self.assertRaises(ValueError):
            load_figures(p)

    def test_load_figures_spending_feed_shape(self):
        doc = {"label": "feed", "records": [
            {"date": "2026-01-01", "recipient": "Clinic",
             "purpose": "health", "amount": 100.0, "entry_id": 1},
            {"date": "2026-01-02", "recipient": "Clinic",
             "purpose": "health", "amount": 50.0, "entry_id": 2},
            {"date": "2026-01-03", "recipient": "School",
             "purpose": "education", "amount": 25.0, "entry_id": 3}]}
        p = os.path.join(self.tmp, "feed.json")
        with open(p, "w") as f:
            json.dump(doc, f)
        figures, label = load_figures(p)
        self.assertEqual(figures["total_expenditures"], 175.0)
        self.assertEqual(figures["expenditure_count"], 3)
        self.assertEqual(figures["distinct_recipients"], 2)

    def test_shipped_dshs_pack_loads_and_is_fully_cited(self):
        pack = load_pack(DSHS_PACK)
        self.assertGreaterEqual(len(pack["rules"]), 8)
        for r in pack["rules"]:
            self.assertTrue(r["citation"].strip())
            self.assertTrue(r["effective_date"].strip())

    def test_shipped_demo_run_shows_every_outcome_class(self):
        a = RuleAuditor.from_file(DSHS_PACK)
        findings, label = a.check_file(DEMO_FIGURES)
        statuses = {f["status"] for f in findings}
        self.assertEqual(statuses, {"pass", "flag", "not-evaluable"})
        self.assertIn("SYNTHETIC", label)


def run_cli(tmp, *args):
    buf = io.StringIO()
    with redirect_stdout(buf):
        code = ledger_cli.main(["--data-dir", tmp] + list(args))
    return code, buf.getvalue()


class TestRuleAuditCLI(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        packs = os.path.join(self.tmp, "rule_packs")
        os.makedirs(packs)
        shutil.copy(DSHS_PACK, os.path.join(packs, "texas-dshs.json"))
        shutil.copy(RUSP_PACK, os.path.join(packs, "us-rusp.json"))

    def test_packs_lists_shipped_packs(self):
        code, out = run_cli(self.tmp, "ruleaudit", "packs")
        self.assertEqual(code, 0)
        self.assertIn("texas-dshs", out)
        self.assertIn("us-rusp", out)

    def test_check_demo_figures(self):
        code, out = run_cli(self.tmp, "ruleaudit", "check",
                            "--pack", "texas-dshs",
                            "--figures", DEMO_FIGURES)
        self.assertEqual(code, 0)
        self.assertIn("PASS", out)
        self.assertIn("FLAG", out)
        self.assertIn("NOT-EVALUABLE", out)
        self.assertIn("citation:", out)

    def test_divergence_dshs_vs_rusp_exactly_one(self):
        code, out = run_cli(self.tmp, "ruleaudit", "divergence",
                            "--pack-a", "texas-dshs",
                            "--pack-b", "us-rusp")
        self.assertEqual(code, 0)
        self.assertEqual(out.count("DIVERGENCE"), 1)
        self.assertIn("newborn_screening_panel_conditions", out)

    def test_check_unknown_pack_errors(self):
        code, out = run_cli(self.tmp, "ruleaudit", "check",
                            "--pack", "nope", "--figures", DEMO_FIGURES)
        self.assertEqual(code, 1)
        self.assertIn("not found", out)


if __name__ == "__main__":
    unittest.main()
