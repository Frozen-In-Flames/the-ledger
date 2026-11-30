# the-ledger

Treasury core for a new nation. Step 1 of the Nation Kit's 17-to-1
reverse-SDG build sequence.

## The idea

Every federal agency is one class with one job. This build centralizes the
five money and audit classes:

- `Treasury` — one job: the books balance. Double-entry public ledger;
  every public dollar in and out is recorded and auditable.
- `TaxCollector` — one job: revenue comes in. Tax calculator and filer on
  the nation's default bracket schedule.
- `SpendingPublisher` — one job: anyone can see where the money went.
  Public spending feed from the Treasury ledger, plus a live USAspending.gov
  reference feed.
- `Mint` — one job: the currency holds its value. Money-supply and
  price-index tracker with a plain stability readout.
- `RuleAuditor` — one job: published agency figures checked against cited
  rules. A rule-based audit template: rule packs are data, every rule
  carries its public citation and effective date, and a rule without a
  citation cannot be loaded. Findings are pass, flag, or not-evaluable
  (figure absent, reported, never silently a pass), and two packs can be
  compared for jurisdictional divergence: shared checks stated with
  different terms. The first pack codifies Texas Department of State
  Health Services requirements from Texas statutes and Sunset Advisory
  Commission materials. The engine is rule-based only; findings come
  from the codified rules and the imported figures, with no learned or
  inferred component.

## SDGs unlocked

This build unlocks **SDG 16 (Peace, Justice and Strong Institutions)** and
**SDG 17 (Partnerships for the Goals)**. Strong institutions need honest
books: a government that cannot show where the money went cannot be
trusted, and a coordination layer for partnerships starts with a ledger
everyone can read.

It is step 1 of the 17-to-1 sequence because everything else in the Nation
Kit spends money. You cannot run a registry, a shield, a sword, commons, or
a safety net without first knowing the books balance.

## Usage

```bash
# Treasury
python3 ledger_cli.py treasury revenue --source income-tax --amount 50000
python3 ledger_cli.py treasury expense --recipient Clinic --amount 12000 --purpose health
python3 ledger_cli.py treasury balance
python3 ledger_cli.py treasury audit

# Tax
python3 ledger_cli.py tax compute --income 50000
python3 ledger_cli.py tax file --filer CIT-001 --income 50000 --year 2026
python3 ledger_cli.py tax collected --year 2026

# Spending
python3 ledger_cli.py spending feed
python3 ledger_cli.py spending federal --fiscal-year 2025 --limit 10
python3 ledger_cli.py spending recipient --name "Lockheed Martin"

# Mint
python3 ledger_cli.py mint record --supply 1000 --price-index 100 --date 2025-01-01
python3 ledger_cli.py mint record --supply 1030 --price-index 102 --date 2026-01-01
python3 ledger_cli.py mint stability

# RuleAuditor: check published figures against a cited rule pack
python3 ledger_cli.py ruleaudit packs
python3 ledger_cli.py ruleaudit check --pack texas-dshs --figures figures.json
python3 ledger_cli.py ruleaudit divergence --pack-a texas-dshs --pack-b us-rusp
```

Recorded `ruleaudit` session (v0.2.0), run on the Texas DSHS pack
against the labeled synthetic demo figures in
`data/samples/dshs_demo_figures.json`. The figures are invented for the
demonstration, so the flags below are the engine working as designed,
not findings about the department:

```
$ python3 ledger_cli.py ruleaudit packs
texas-dshs | Texas | Texas Department of State Health Services | 10 rules
us-rusp | United States (federal reference) | Health Resources and Services Administration, Recommended Uniform Screening Panel | 1 rule
$ python3 ledger_cli.py ruleaudit check --pack texas-dshs --figures data/samples/dshs_demo_figures.json
pack: texas-dshs (Texas) | figures: SYNTHETIC DEMO FIGURES: invented for demonstration of the Agency Rule Auditor against the Texas DSHS rule pack, not the department's published figures. The annual vital statistics figure is deliberately absent so the run shows a not-evaluable finding.
PASS TXDSHS-001 sunset_continuation_year: sunset_abolition_year = 2027 >= 2027
PASS TXDSHS-002 newborn_screening_coverage: newborn_screened_pct_of_births = 0.97 >= 0.95
FLAG TXDSHS-003 newborn_screening_panel_conditions: newborn_panel_conditions_screened = 59 >= 64
PASS TXDSHS-004 immunization_registry_operational: required item reported present
PASS TXDSHS-005 notifiable_conditions_list_published: required item reported present
FLAG TXDSHS-006 notifiable_reports_timely: notifiable_reports_within_timeframe_pct = 0.84 >= 0.9
PASS TXDSHS-007 maternal_mortality_biennial_report: required item reported present
PASS TXDSHS-008 hospital_discharge_data_published: required item reported present
PASS TXDSHS-009 limited_scope_sunset_review: required item reported present
NOT-EVALUABLE TXDSHS-010 annual_vital_statistics_report: figure annual_vital_statistics_report_published absent from the figures file
findings: 7 pass, 2 flag, 1 not-evaluable
$ python3 ledger_cli.py ruleaudit divergence --pack-a texas-dshs --pack-b us-rusp
DIVERGENCE newborn_screening_panel_conditions
  texas-dshs (Texas) TXDSHS-003: >= 64 core and secondary panel conditions
  us-rusp (United States (federal reference)) RUSP-001: >= 38 core panel conditions recommended for screening
```

(The full session, with each finding's citation line, is reproduced in
the v0.2.0 release notes.)

Data lives in `data/` (JSON). `--data-dir` overrides the location.

## Data sources and labels

- Treasury ledger, tax returns, mint observations: recorded locally by this
  tool, labeled with entry date and record time.
- US federal feed: USAspending.gov
  `/api/v2/search/spending_by_category/recipient/`, pulled live at runtime,
  free and keyless. Recipient totals are matched by recipient-name tokens.
  Federal obligations only; excludes state and local spending.
- Cache (`data/spending_cache.json`) is fallback only, always labeled with
  its pull date. `--refresh` forces a fresh live pull.
- Rule packs (`data/rule_packs/`): hand-codified from the public sources
  named in each rule's citation, with the cited text's effective date.
  Rules are data, added rule by rule; each addition carries its source.
- Audit figures: imported files (flat JSON, a JSON object with a
  "figures" member, a figure,value CSV, or a SpendingPublisher feed
  document). Demo figures in `data/samples/` are synthetic and labeled.

Every figure carries its source and date. Estimates are never presented
as exacts.

## Related work

The name-token matching used for USAspending recipients is the same
method used by
[sp500-corporate-stack](https://github.com/Frozen-In-Flames/sp500-corporate-stack),
which maps business capabilities onto S&P 500 vendors, and by
[mergers-and-acquisitions-for-peace](https://github.com/Frozen-In-Flames/mergers-and-acquisitions-for-peace),
which screens defense acquisition pairs from patent portfolios and
USAspending awards. When a Nation Kit core needs a vendor or
procurement view, the S&P 500 stack is the map of record for that
family.

## Honest limits

- The tax schedule is the nation's default (0%/10%/20%/30% at
  12k/40k/100k), fully configurable; it is a starting point, not tax law.
- The Mint's stability readout is descriptive, not monetary policy; it
  reports what happened, it does not prescribe rates.
- USAspending recipient matching is by name tokens; near-name collisions
  are possible and the match method is recorded per query.
- Treasury enforces no-spend-beyond-cash at the tool level; real
  appropriation authority is a legal layer above this code.
- Tests run with no network access; live behavior is demonstrated, not
  unit-tested.
- RuleAuditor checks imported figures against codified rules and
  reports arithmetic outcomes. A flag means a figure does not satisfy
  the stated rule as codified; it is not a finding about an agency's
  conduct. Rules are hand-codified: no component of the engine reads
  legal documents or infers rules, and the pack's coverage is the
  rules it cites, not the agency's full legal obligations.

## TRL

TRL 8: system complete and qualified. 42/42 tests green, CLI demonstrated
end to end on live data, v0.2.0 released. The gap to 9 is operational use:
a real treasury running real books on it.

## License

Apache-2.0. Not financial or tax advice.
