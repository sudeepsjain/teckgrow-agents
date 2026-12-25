"""Find recurring payments in bank transactions: plain rules, no model.

A payee is recurring when it is paid in at least two different months, at most twice a month,
for a similar amount (bills such as electricity and card payments may vary more). A single
insurance premium is treated as yearly. Day-to-day spending (groceries, dining, fuel, cash,
shopping, travel) is left out, however often it happens.
"""
from __future__ import annotations

import re
from datetime import date, timedelta
from statistics import median

from . import categorise

SKIP = {"groceries", "dining", "cash", "shopping", "transport", "transfer_own", "peer_transfer", "travel",
        "health", "refund", "salary", "interest", "home_services"}
# payees whose kind is known may change by any amount (a price rise, a plan change); an unknown payee
# counts only if its amounts are similar, so two different purchases from one shop aren't a "bill"
KNOWN = {"utilities", "credit_card_bill", "subscriptions", "fitness", "education", "household_help", "rent",
         "loan_emi", "investment", "insurance"}
EXTRA = [(r"SUBSCRIPTION|\bSI\b.*(FLIX|MUSIC|PRIME|PLUS)", "subscriptions"), (r"\bGYM\b|FITNESS|YOGA", "fitness"),
         (r"SCHOOL|\bFEES?\b|TUITION|COLLEGE", "education"), (r"\bSALARY\b", "household_help"),
         (r"FUEL|PETROL|DIESEL", "transport")]
NOISE = {"UPI", "NEFT", "IMPS", "RTGS", "ACH", "D", "DR", "CR", "NACH", "BILLDESK", "IB", "BILLPAY", "SI", "POS",
         "CHQ", "P", "A", "PA", "NWD", "TO", "BY", "TXN", "REF", "CONS", "POLICY"}
MONTHS = {"JAN", "FEB", "MAR", "APR", "MAY", "JUN", "JUL", "AUG", "SEP", "OCT", "NOV", "DEC"}
KEEP_UPPER = {"EMI", "SIP", "MF", "ELSS", "ATM", "LIC", "AC"}
YEARLY_HINT = re.compile(r"INSURANCE|PREMIUM|ANNUAL|RENEWAL|YEARLY", re.I)


def category(t: dict, holder: str) -> str:
    if t["amount"] < 0:
        n = t["narration"].upper()
        for rx, cat in EXTRA:
            if re.search(rx, n):
                return cat
    return categorise.rule(t, holder) or "other"


def payee(narration: str) -> str:
    """'UPI-RAJESH KULKARNI-rajesh.k@okbank-RENT SEP26' -> 'Rajesh Kulkarni Rent'."""
    words = []
    for w in re.split(r"[\s\-/,:]+", narration.upper()):
        if not w or "@" in w or re.search(r"\d", w) or w.startswith("XX") or w in NOISE:
            continue
        w = re.sub(r"[^A-Z&.']", "", w)
        if not w or w in MONTHS or w in NOISE:
            continue
        words.append(w)
    return " ".join(w if w in KEEP_UPPER else w.title() for w in words[:5]) or narration[:30]


def _add_months(d: date, n: int, day: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last = (date(y + (m == 12), m % 12 + 1, 1) - timedelta(days=1)).day
    return date(y, m, min(day, last))


def find(transactions: list[dict], holder: str = "", as_of: str | None = None) -> dict:
    debits = [t for t in transactions if t["amount"] < 0]
    if not transactions:
        return {"as_of": as_of, "items": [], "first": None}
    end = date.fromisoformat(as_of or max(t["date"] for t in transactions))
    first = min(t["date"] for t in transactions)
    groups: dict[str, list[dict]] = {}
    for t in debits:
        groups.setdefault(payee(t["narration"]).upper(), []).append(t)
    items = []
    for key, ts in groups.items():
        ts.sort(key=lambda t: t["date"])
        cat = category(ts[-1], holder)
        if cat in SKIP:
            continue
        months = sorted({t["date"][:7] for t in ts})
        amounts = [-t["amount"] for t in ts]
        per_month = len(ts) / len(months)
        if len(months) >= 2 and per_month <= 2:
            spread = max(amounts) / min(amounts)
            if spread > 1.6 and cat not in KNOWN:
                continue
            every = "monthly"
        elif len(ts) == 1 and YEARLY_HINT.search(ts[0]["narration"]):
            every = "yearly"
        else:
            continue
        day = int(median(int(t["date"][8:]) for t in ts))
        last = date.fromisoformat(ts[-1]["date"])
        if every == "monthly":
            nxt = _add_months(end, 0, day)
            if nxt <= end:
                nxt = _add_months(end, 1, day)
            # expected in the statement's last month but not there: missed (only if it was due by then)
            due_this_month = _add_months(end, 0, day)
            missed = (end.strftime("%Y-%m") not in months and due_this_month <= end
                      and len(months) >= 2 and months[-1] == _add_months(end, -1, 1).strftime("%Y-%m"))
        else:
            nxt = _add_months(last, 12, last.day)
            missed = False
        # the latest change of 10% or more against the payment before it (card bills follow spending, not a price)
        change = None
        if cat != "credit_card_bill":
            for k in range(len(amounts) - 1, 0, -1):
                pct = round(100 * (amounts[k] - amounts[k - 1]) / amounts[k - 1])
                if abs(pct) >= 10:
                    change = {"from": amounts[k - 1], "to": amounts[k], "change_pct": pct, "on": ts[k]["date"]}
                    break
        items.append({
            "payee": payee(ts[-1]["narration"]), "category": cat, "every": every,
            "typical": round(median(amounts), 2), "last_amount": amounts[-1], "last_paid": ts[-1]["date"],
            "usual_day": day, "next_due": nxt.isoformat(), "times_seen": len(ts), "months_seen": len(months),
            "missed_this_month": bool(missed), "change": change,
            "yearly_cost": round(median(amounts) * (12 if every == "monthly" else 1), 2),
            "essential": cat in categorise.ESSENTIAL,
        })
    items.sort(key=lambda i: (i["every"] != "monthly", -i["typical"]))
    return {"as_of": end.isoformat(), "first": first, "items": items}


def next_after(item: dict, today: date) -> date:
    """The next date this payment is expected after today, from its usual day (or a year after the last one)."""
    if item["every"] == "monthly":
        d = _add_months(today, 0, item["usual_day"])
        return d if d > today else _add_months(today, 1, item["usual_day"])
    d = date.fromisoformat(item["next_due"])
    while d <= today:
        last = d
        d = _add_months(last, 12, last.day)
    return d


def committed(item: dict) -> bool:
    """Counted in 'committed every month': card bills follow your spending, so they're listed but not counted."""
    return item["every"] == "monthly" and item["category"] != "credit_card_bill"


def monthly_income(transactions: list[dict], holder: str = "") -> float:
    """Average take-home pay a month, from salary credits."""
    pay: dict[str, float] = {}
    for t in transactions:
        if t["amount"] > 0 and categorise.rule(t, holder) == "salary":
            pay[t["date"][:7]] = pay.get(t["date"][:7], 0) + t["amount"]
    return round(sum(pay.values()) / len(pay), 2) if pay else 0.0
