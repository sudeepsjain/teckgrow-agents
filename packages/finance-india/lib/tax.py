"""India income-tax helpers: 80C and 80D evidence, and unrealised capital gains.

The rules are dated. Tax law changes in most Budgets, so every answer says which rules it used
and that a chartered accountant should confirm before acting. 80C and 80D reduce tax only under
the old regime.
"""
from __future__ import annotations

import re
from datetime import date

RULES = {
    "as_of": "rules in force from 23 July 2024 (Finance Act 2024); check for later Budget changes",
    "limit_80c": 150_000,
    "limit_80d": 25_000,              # self, spouse and children, below 60
    "limit_80d_senior": 50_000,
    "ltcg_equity_exempt": 125_000,    # a financial year, listed shares and equity funds (section 112A)
    "ltcg_equity_rate_pct": 12.5,
    "stcg_equity_rate_pct": 20.0,
    "long_term_months_listed": 12,
}


def fy(d: date) -> tuple[date, date]:
    start = date(d.year if d.month >= 4 else d.year - 1, 4, 1)
    return start, date(start.year + 1, 3, 31)


def fy_label(d: date) -> str:
    s, e = fy(d)
    return f"FY {s.year}-{str(e.year)[2:]}"


def fy_words(d: date) -> str:
    s, e = fy(d)
    return f"the financial year April {s.year} to March {e.year}"


def months_elapsed(start: date, upto: date) -> int:
    return (upto.year - start.year) * 12 + upto.month - start.month + 1


def kind_of(h: dict) -> str:
    """How a holding's gains are taxed."""
    if h.get("asset_class") == "equity":
        return "equity"
    if h.get("asset_class") == "gold" and h.get("kind") in ("etf", "stock"):
        return "listed_other"
    if h.get("asset_class") in ("debt", "cash"):
        return "debt"
    return "other"


def deductions(transactions: list[dict], purchases: list[dict], holdings: list[dict], profile: dict,
               policies: list[dict], as_of: date) -> dict:
    start, end = fy(as_of)
    in_fy = lambda d: start.isoformat() <= d <= as_of.isoformat()
    names = {h["symbol"]: h["name"] for h in holdings}
    elss_codes = {s for s, n in names.items() if re.search(r"ELSS|TAX SAVER", n, re.I)}
    elss = [p for p in purchases if p["code"] in elss_codes and in_fy(p["date"])]
    elss_total = round(sum(p["amount"] for p in elss), 2)
    # ELSS SIP debits in the bank with no units in the CAS (the fund house hasn't allotted them, or the CAS is older)
    amc = {names[c].split()[0].upper() for c in elss_codes}
    bought = {(p["date"][:7], p["amount"]) for p in elss}
    unallotted = [{"date": t["date"], "amount": -t["amount"]} for t in transactions
                  if t["amount"] < 0 and in_fy(t["date"]) and re.search(r"\bMF\b|SIP", t["narration"].upper())
                  and any(a in t["narration"].upper() for a in amc) and (t["date"][:7], -t["amount"]) not in bought]
    life_types = {"term_life", "endowment", "ulip", "life"}
    life_insurers = {p["insurer"].split()[0].upper() for p in policies if p.get("type") in life_types}
    health_insurers = {p["insurer"].split()[0].upper() for p in policies if p.get("type") == "health"}
    life, health = [], []
    for t in transactions:
        n = t["narration"].upper()
        if t["amount"] >= 0 or not in_fy(t["date"]):
            continue
        if re.search(r"HEALTH|MEDICLAIM", n) or any(i in n for i in health_insurers):
            health.append({"date": t["date"], "amount": -t["amount"], "paid_to": n[:40]})
        elif re.search(r"\bLIFE|\bLIC\b", n) or any(i in n for i in life_insurers):
            life.append({"date": t["date"], "amount": -t["amount"]})
    life_total = round(sum(x["amount"] for x in life), 2)
    epf_month = profile.get("epf_employee_monthly")
    months = months_elapsed(start, as_of)
    epf = round(epf_month * months, 2) if epf_month else None
    used = elss_total + life_total + (epf or 0)
    health_total = round(sum(x["amount"] for x in health), 2)
    health_due = [{"insurer": p["insurer"], "premium": p["premium"], "due": p["next_due"]}
                  for p in policies if p.get("type") == "health" and p.get("next_due") and p["next_due"] <= end.isoformat()]
    return {
        "financial_year": fy_label(as_of), "evidence_up_to": as_of.isoformat(),
        "section_80c": {"elss": elss_total, "life_insurance": life_total, "epf": epf,
                        "used": round(used, 2), "limit": RULES["limit_80c"],
                        "room_left": round(max(RULES["limit_80c"] - used, 0), 2)},
        "elss_debits_without_units": unallotted,
        "section_80d": {"health_premiums_paid": health_total, "limit": RULES["limit_80d"],
                        "due_later_this_year": health_due},
        "note_regime": "80C and 80D reduce tax only under the old regime; under the new regime (the default) they don't count.",
        "note_epf": None if epf_month else "EPF contributions aren't in your data: add epf_employee_monthly to profile.json.",
        "rules": RULES["as_of"],
    }


def gains(holdings: list[dict], purchases: list[dict]) -> dict:
    """Unrealised gains, grouped by how they're taxed, with the short-term part where purchase dates are known."""
    rows = []
    for h in holdings:
        if not h.get("cost"):
            continue
        as_of = date.fromisoformat(h["as_of"])
        cutoff = date(as_of.year - 1, as_of.month, min(as_of.day, 28)).isoformat()
        recent = [p for p in purchases if p["code"] == h["symbol"] and p["date"] > cutoff]
        price = h["value"] / h["units"] if h.get("units") else None
        st_gain = round(sum(p["units"] * price - p["amount"] for p in recent), 2) if price else 0
        rows.append({"name": h["name"], "taxed_as": kind_of(h), "gain": round(h["value"] - h["cost"], 2),
                     "gain_pct": round(100 * (h["value"] / h["cost"] - 1), 1), "short_term_known": st_gain,
                     "dates_known": bool(recent) or h.get("kind") == "fund", "as_of": h["as_of"]})
    for r in rows:
        # selling just this one, nothing else realised this year: equity long-term after the allowance;
        # other kinds depend on the holding period or your slab, so no figure is given
        if r["taxed_as"] == "equity":
            lt = max(r["gain"] - r["short_term_known"], 0)
            r["tax_if_sold_alone"] = round(max(lt - RULES["ltcg_equity_exempt"], 0) * RULES["ltcg_equity_rate_pct"] / 100
                                           + max(r["short_term_known"], 0) * RULES["stcg_equity_rate_pct"] / 100, 2)
    rows.sort(key=lambda r: -r["gain"])
    by = {}
    for r in rows:
        b = by.setdefault(r["taxed_as"], {"gain": 0.0, "short_term_known": 0.0})
        b["gain"] = round(b["gain"] + r["gain"], 2)
        b["short_term_known"] = round(b["short_term_known"] + r["short_term_known"], 2)
    eq = by.get("equity", {"gain": 0, "short_term_known": 0})
    lt_eq = max(eq["gain"] - eq["short_term_known"], 0)
    exempt = RULES["ltcg_equity_exempt"]
    return {
        "holdings": rows, "by_tax_type": by,
        "equity_long_term_if_sold": round(lt_eq, 2),
        "tax_free_allowance": exempt,
        "tax_if_all_equity_sold": round(max(lt_eq - exempt, 0) * RULES["ltcg_equity_rate_pct"] / 100
                                        + eq["short_term_known"] * RULES["stcg_equity_rate_pct"] / 100, 2),
        "harvest_up_to": round(min(lt_eq, exempt), 2),
        "note_dates": "Purchase dates come from your mutual fund statement only. Shares and ETFs are treated as held "
                      "over a year, and SIP units bought before the statement period aren't separated out, so the "
                      "long-term figure may be too high.",
        "note_debt": "Debt and liquid fund gains are taxed at your slab rate (units bought after 1 April 2023).",
        "note_harvest": "Up to ₹1.25 lakh of long-term equity gains a financial year are tax-free, less any you "
                        "have already realised this year.",
        "rules": RULES["as_of"],
    }
