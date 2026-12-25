"""Bills and subscriptions: what you pay regularly, what's due next, and what changed.

Reads bank transactions only. Recurring payments are found by plain rules (same payee in two or
more months, a similar amount), not by a model, so the same statements always give the same list.
For hard questions, amounts go to the large model as a share of your monthly take-home income.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from tgagent import masking
from tgagent.masking import Vault

from ..lib import recurring
from ..lib.common import FinanceAgent, day_text, lakh, rupees_in, shape

LABEL = {"rent": "rent", "loan_emi": "loan EMI", "investment": "SIP", "credit_card_bill": "card bill",
         "utilities": "utility", "insurance": "insurance", "subscriptions": "subscription", "fitness": "fitness",
         "education": "fees", "household_help": "household help", "other": "other"}


class Agent(FinanceAgent):
    name = "Bills and subscriptions"
    data_description = "recurring payments found in your bank statements: rent, EMIs, SIPs, bills, fees and subscriptions"
    intents = {
        "recurring": "every regular payment: rent, EMIs, SIPs, utility bills, fees, household help, subscriptions",
        "upcoming": "which bills and payments are due next, and when",
        "changes": "bills or subscriptions that went up or down",
        "missed": "a regular payment that didn't happen this month",
        "subscriptions": "subscriptions and memberships and what they cost a year",
        "committed": "how much is committed every month before any day-to-day spending",
    }
    routing_hints = ["Questions about regular payments, bills, due dates, subscriptions, or a bill that went up "
                     "belong to the bills agent. Questions about total spending by category or month belong to "
                     "cashflow.spending, if it is listed."]
    escalate = r"\b(should i (cancel|keep|switch|drop)|worth (it|keeping)|cut (down|back)|negotiate|cheaper)\b"
    llm_instructions = (
        "The person is in India. Amounts are shown as a percentage of their monthly take-home income: keep those "
        "units and never guess rupee figures. Be practical and brief.")
    routing_tests = [("What bills are due next week?", "routine"), ("Which subscriptions do I pay for?", "routine"),
                     ("Should I cancel my gym membership to save money?", "hard")]
    examples = ["What do I pay every month?", "Which bills are due in the next two weeks?",
                "Did any bill go up recently?", "Which subscriptions do I pay for, and what do they cost a year?"]
    stale_days = 45
    today: date | None = None        # tests set a fixed date

    def view(self, data: dict) -> dict:
        s, _ = shape(data)
        s["recurring"] = recurring.find(s["transactions"], s["profile"].get("name", ""))
        s["income"] = recurring.monthly_income(s["transactions"], s["profile"].get("name", ""))
        return s

    def snapshot(self, rows: dict, totals: dict) -> dict:
        r = totals["recurring"]
        by = {i["payee"].upper(): i for i in r["items"]}
        monthly = sum(i["typical"] for i in r["items"] if recurring.committed(i))
        txns = []
        for t in rows["transactions"]:
            i = by.get(recurring.payee(t["narration"]).upper())
            if i and t["amount"] < 0:
                txns.append({**t, "payee": i["payee"], "kind": LABEL.get(i["category"], i["category"]),
                             "every": i["every"], "next_due": i["next_due"]})
        txns.sort(key=lambda t: (t["payee"], t["date"]))
        return {"summary": [["Regular payments", f"{len(by)} found in statements from {r['first']} to {r['as_of']}"],
                            ["Committed every month", lakh(monthly)],
                            ["Not counted", "card bills (they follow your spending) and day-to-day spending"]],
                "sections": [{"title": "Payments behind each regular payment", "type": "transactions", "rows": txns,
                              "note": "Found by fixed rules. Leave out a transaction here if it isn't really a regular payment.",
                              "columns": [["payee", "Payee"], ["kind", "Kind"], ["every", "How often"],
                                          ["date", "Date"], ["amount", "Amount", "money"], ["next_due", "Next due"]]}]}

    def facts(self, intent: str, question: str, data: dict) -> dict:
        r = data["recurring"]
        if not r["items"]:
            return {"note": "No regular payments found yet: add a bank statement source covering at least two months."}
        items = r["items"]
        brief = lambda i: {"payee": i["payee"], "kind": LABEL.get(i["category"], i["category"]),
                           "amount": i["typical"], "every": i["every"]}
        base = {"statements_up_to": r["as_of"]}
        if intent == "upcoming":
            days = 31
            m = re.search(r"(\d+)\s*days?|(next|this) week|(two|2) weeks|fortnight", question.lower())
            if m:
                days = int(m.group(1)) if m.group(1) else (7 if m.group(2) else 14)
            today = self.today or date.today()
            end = today + timedelta(days=days)
            due = sorted(((recurring.next_after(i, today), i) for i in items), key=lambda x: x[0])
            due = [(d, i) for d, i in due if d <= end]
            out = {**base, "today": today.isoformat(), "window": f"the next {days} days",
                   "due": [{**brief(i), "due": d.isoformat()} for d, i in due],
                   "total_due": round(sum(i["typical"] for _, i in due), 2)}
            if (today - date.fromisoformat(r["as_of"])).days > 3:
                out["note_dates"] = (f"Your statements end on {r['as_of']}, so these dates are expected from each "
                                     "payment's usual day, not seen yet.")
            return out
        if intent == "changes":
            ch = [{"payee": i["payee"], "from": i["change"]["from"], "to": i["change"]["to"],
                   "change_pct": i["change"]["change_pct"], "on": i["change"]["on"]} for i in items if i["change"]]
            return {**base, "changes": ch} if ch else {**base, "note": "No regular payment changed by 10% or more."}
        if intent == "missed":
            miss = [{**brief(i), "usually_on_day": i["usual_day"], "last_paid": i["last_paid"]}
                    for i in items if i["missed_this_month"]]
            return {**base, "missed": miss} if miss else {
                **base, "note": f"Every monthly payment due by {r['as_of']} went through."}
        if intent == "subscriptions":
            subs = [i for i in items if i["category"] in ("subscriptions", "fitness")]
            return {**base, "subscriptions": [{**brief(i), "yearly_cost": i["yearly_cost"]} for i in subs],
                    "yearly_total": round(sum(i["yearly_cost"] for i in subs), 2)}
        monthly = [i for i in items if recurring.committed(i)]
        out = {**base, "monthly_total": round(sum(i["typical"] for i in monthly), 2),
               "essential_total": round(sum(i["typical"] for i in monthly if i["essential"]), 2),
               "sip_total": round(sum(i["typical"] for i in monthly if i["category"] == "investment"), 2)}
        card = [i for i in items if i["category"] == "credit_card_bill"]
        if card:
            out["note_card_bills"] = "Card bills are listed but not counted as committed: they follow your spending."
        if data["income"]:
            out["share_of_income_pct"] = round(100 * out["monthly_total"] / data["income"], 1)
        if intent == "committed":
            return out
        out["payments"] = [{**brief(i), "usually_on_day": i["usual_day"]} for i in items]
        return out

    def build_vault(self, data: dict) -> Vault:
        v = self.base_vault(data)
        income = data.get("income") or 0

        def pct(rupees: float) -> str:
            return f"{100 * rupees / income:.1f}% of income" if income else "an unknown share of income"

        def restore(text: str) -> str:
            return re.sub(r"(\d+(?:\.\d+)?)% of income",
                          lambda m: f"{m.group(0)} (≈ {lakh(float(m.group(1)) * income / 100)})", text) if income else text

        v.convert = lambda text: rupees_in(text, pct)
        v.restore = restore
        v.pct = pct
        return v

    def masked_context(self, data: dict, v: Vault, question: str) -> str:
        pct = v.pct
        r = data["recurring"]
        lines = ["Units: amounts are a percentage of PERSON_1's monthly take-home income.",
                 f"Regular payments found in bank statements up to {day_text(r['as_of'])}:"]
        for i in r["items"]:
            # people are already masked by name; shops, banks and insurers go as PAYEE_n, restored on this PC
            known = masking.replace_patterns(masking.replace_known(i["payee"], v))
            label = known if known != i["payee"] else v.token("PAYEE", i["payee"])
            change = f"; changed {i['change']['change_pct']:+d}% recently" if i["change"] else ""
            lines.append(f"- {label} ({LABEL.get(i['category'], i['category'])}, {i['every']}): {pct(i['typical'])}{change}")
        monthly = sum(i["typical"] for i in r["items"] if recurring.committed(i))
        lines.append(f"Committed every month: {pct(monthly)}.")
        return "\n".join(lines)

    def selftest(self, sample: dict) -> dict:
        data = self.view(sample)
        items = data["recurring"]["items"]
        kinds = {i["category"] for i in items}
        want = {"rent", "loan_emi", "investment", "utilities", "subscriptions", "fitness"}
        checks = [{"name": "Bills: regular payments found", "result": "pass" if want <= kinds else "fail",
                   "detail": f"{len(items)} regular payments; kinds: {', '.join(sorted(kinds))}."}]
        rise = [i for i in items if i["change"] and i["change"]["change_pct"] > 0]
        checks.append({"name": "Bills: a bill that went up is noticed", "result": "pass" if rise else "fail",
                       "detail": ", ".join(f"{i['payee']} {i['change']['change_pct']:+d}%" for i in rise) or "none found"})
        vault = self.build_vault(data)
        for ident in sample.get("identifiers", []):
            vault.secret(str(ident))
        q = "Should I cancel StreamFlix to pay Rajesh Kulkarni ₹45,000 rent on time?"
        masked = masking.mask_text(q, vault)
        leaks = masking.leak_check(masked + "\n" + self.masked_context(data, vault, q), vault, self.leak_extra)
        checks.append({"name": "Bills: masking before anything leaves",
                       "result": "pass" if "Rajesh" not in masked and not leaks else "fail",
                       "detail": f"Masked question: {masked}" + (f" Problems: {leaks}" if leaks else "")})
        return {"checks": checks, "passed": all(c["result"] != "fail" for c in checks)}
