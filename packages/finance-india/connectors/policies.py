"""Insurance policies you type in: policies.csv, one row a policy.

Columns: type, insurer, policy_number, insured, sum_assured, premium, frequency, next_due, nominee, note
type is one of term_life, health, vehicle, home, personal_accident, endowment, ulip, employer_health;
frequency is yearly, half_yearly, quarterly, monthly or none (cover your employer pays for).
"""
from __future__ import annotations

import csv
from datetime import date
from pathlib import Path

NAME = "Insurance policies"
TYPES = {"term_life", "health", "vehicle", "home", "personal_accident", "endowment", "ulip", "employer_health"}
FREQ = {"yearly": 12, "half_yearly": 6, "quarterly": 3, "monthly": 1, "none": 0}
COLUMNS = ["type", "insurer", "policy_number", "insured", "sum_assured", "premium", "frequency", "next_due"]


def detect(path: Path) -> bool:
    return path.name.lower() == "policies.csv"


def parse(path: Path, options: dict | None = None) -> dict:
    from . import ConnectorError, num

    rows = list(csv.DictReader(path.read_text(encoding="utf-8-sig").splitlines()))
    if not rows:
        raise ConnectorError(f"{NAME}: {path.name} has no policies")
    missing = [c for c in COLUMNS if c not in rows[0]]
    if missing:
        raise ConnectorError(f"{NAME}: {path.name} needs the columns {', '.join(missing)}")
    policies, ids = [], []
    for i, r in enumerate(rows, 2):
        t, f = r["type"].strip().lower(), (r["frequency"].strip().lower() or "yearly")
        if t not in TYPES:
            raise ConnectorError(f"{NAME}: row {i} has type '{r['type']}'; use one of {', '.join(sorted(TYPES))}")
        if f not in FREQ:
            raise ConnectorError(f"{NAME}: row {i} has frequency '{r['frequency']}'; use one of {', '.join(FREQ)}")
        due = r["next_due"].strip()
        if due:
            try:
                date.fromisoformat(due)
            except ValueError:
                raise ConnectorError(f"{NAME}: row {i} next_due '{due}' isn't a date like 2027-01-15")
        policies.append({
            "type": t, "insurer": r["insurer"].strip(), "policy_number": r["policy_number"].strip(),
            "insured": r["insured"].strip(), "sum_assured": num(r["sum_assured"]), "premium": num(r["premium"] or "0"),
            "frequency": f, "next_due": due or None, "nominee": (r.get("nominee") or "").strip(),
            "note": (r.get("note") or "").strip(), "source": path.name,
        })
        ids += [r["policy_number"].strip(), (r.get("nominee") or "").strip()]
    return {"policies": policies, "identifiers": [x for x in ids if x]}
