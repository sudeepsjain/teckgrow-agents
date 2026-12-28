"""Insurance: your policies, renewals coming up, premiums paid, and whether the cover looks enough.

Reads the policies you list in policies.csv, bank transactions (to see premiums paid and your
take-home pay), loans and your profile. Cover checks use common rules of thumb and say so. For
hard questions, amounts go to the large model in years of take-home income, and policy numbers,
insurers and nominees are masked.
"""
from __future__ import annotations

import re
from datetime import date, timedelta

from tgagent import masking
from tgagent.masking import Vault

from ..lib import recurring
from ..lib.common import FinanceAgent, lakh, rupees_in, shape

LIFE = {"term_life", "endowment", "ulip"}
HEALTH = {"health", "employer_health"}
TYPE_TEXT = {"term_life": "term life", "health": "health", "employer_health": "employer's group health",
             "vehicle": "vehicle", "home": "home", "personal_accident": "personal accident",
             "endowment": "endowment", "ulip": "ULIP"}
MONTHS = {"yearly": 12, "half_yearly": 6, "quarterly": 3, "monthly": 1}
LIFE_MULTIPLE = 10          # rule of thumb: cover of 10 years' take-home pay, plus loans (a setting from 0.4)
HEALTH_FLOOR = 1_000_000    # rule of thumb: ₹10 lakh of your own family cover in a city (a setting from 0.4)


def _back(d: date, months: int) -> date:
    y, m = divmod(d.month - 1 - months, 12)
    return date(d.year + y, m + 1, min(d.day, 28))


class Agent(FinanceAgent):
    name = "Insurance"
    data_description = "your insurance policies (life, health, vehicle), renewal dates, premiums and cover"
    intents = {
        "policies": "which policies you have, cover and premium",
        "renewals": "renewals and premiums due soon, or overdue",
        "premiums": "whether premiums were paid, and what insurance costs a year",
        "cover_check": "life and health cover compared with common rules of thumb, and the gap",
    }
    routing_hints = ["Questions about insurance, policies, cover, renewals or premiums belong to the insurance "
                     "agent. Tax deductions for premiums belong to the tax agent, if it is listed."]
    # "is my cover enough?" asks for a judgement; "compared with the rule of thumb" is a look-up
    escalate = (r"\b(which (policy|plan|insurer)|should i (buy|add|increase|surrender|port|switch)|top[- ]?up|rider|"
                r"claim|enough|adequate|sufficient)\b")
    llm_instructions = (
        "The person is in India. Amounts are in YI, years of the person's take-home income: keep YI units exactly "
        "and never guess rupee figures. Explain trade-offs and what an IRDAI-registered adviser should check. "
        "Don't recommend a specific insurer or product.")
    routing_tests = [("When is my car insurance due?", "routine"), ("How much life cover do I have?", "routine"),
                     ("How does my life cover compare with the usual rule of thumb?", "routine"),
                     ("Should I buy a super top-up health policy?", "hard")]
    examples = ["Which insurance renewals are due in the next month?", "How does my life cover compare with the usual rule of thumb?",
                "Did I pay my term insurance premium?", "What do I spend on insurance a year?"]
    stale_days = None
    correctable = {"policies": {"sum_assured": "number", "premium": "number"}}
    today: date | None = None        # tests set a fixed date

    def _today(self) -> date:
        return self.today or date.today()

    def view(self, data: dict) -> dict:
        s, _ = shape(data)
        s.setdefault("policies", [])
        s["income"] = recurring.monthly_income(s["transactions"], s["profile"].get("name", ""))
        return s

    def snapshot(self, rows: dict, totals: dict) -> dict:
        pols = [{**p, "kind": TYPE_TEXT.get(p["type"], p["type"]), "policy_ending": "…" + p["policy_number"][-4:]}
                for p in rows["policies"]]
        yearly = sum(p["premium"] * 12 / MONTHS[p["frequency"]] for p in totals["policies"] if p["frequency"] in MONTHS)
        return {"summary": [["Policies", str(len(totals["policies"]))], ["Premiums a year", lakh(yearly)]],
                "sections": [{"title": "Policies", "type": "policies", "rows": pols,
                              "columns": [["kind", "Kind"], ["insurer", "Insurer"], ["policy_ending", "Policy"],
                                          ["sum_assured", "Cover", "money"], ["premium", "Premium", "money"],
                                          ["frequency", "How often"], ["next_due", "Next due"]]}]}

    # ---- plain-code checks -----------------------------------------------------------
    def premium_status(self, data: dict) -> list[dict]:
        txns = data["transactions"]
        first = min((t["date"] for t in txns), default=None)
        last = max((t["date"] for t in txns), default=None)
        out = []
        for p in data["policies"]:
            if p["frequency"] not in MONTHS or not p["premium"]:
                continue
            key = p["insurer"].split()[0].upper()
            paid = [t for t in txns if t["amount"] < 0 and key in t["narration"].upper()
                    and abs(-t["amount"] - p["premium"]) <= 0.05 * p["premium"]]
            row = {"policy": f"{TYPE_TEXT[p['type']]} ({p['insurer']})", "premium": p["premium"]}
            if paid:
                row.update(status="paid", paid_on=paid[-1]["date"], amount_paid=-paid[-1]["amount"])
            elif p["next_due"] and first:
                prev = _back(date.fromisoformat(p["next_due"]), MONTHS[p["frequency"]]).isoformat()
                if first <= prev <= last:
                    row.update(status="not found", due_was=prev,
                               note="A premium was due in the period your statements cover, but no matching payment was found.")
                else:
                    row.update(status="outside statements",
                               note=f"Last due {prev}, outside the statements you added ({first} to {last}).")
            else:
                row.update(status="no statements")
            out.append(row)
        return out

    def _rule(self, name: str, default):
        try:
            return self.settings.get(name, default)
        except AttributeError:          # a core older than 0.4 has no settings
            return default

    def cover(self, data: dict) -> dict:
        life_multiple = self._rule("life_multiple", LIFE_MULTIPLE)
        health_floor = self._rule("health_floor", HEALTH_FLOOR)
        income_year = data["income"] * 12
        loans = sum(l["value"] for l in data.get("liabilities", []))
        life = sum(p["sum_assured"] for p in data["policies"] if p["type"] in LIFE)
        own_health = sum(p["sum_assured"] for p in data["policies"] if p["type"] == "health")
        employer = sum(p["sum_assured"] for p in data["policies"] if p["type"] == "employer_health")
        need = life_multiple * income_year + loans
        out = {"life_cover": life, "life_cover_needed": round(need, 2), "life_gap": round(max(need - life, 0), 2),
               "life_cover_years_of_income_x": round(life / income_year, 1) if income_year else None,
               "rule_life": f"{life_multiple:g} years of take-home pay plus loans outstanding",
               "health_cover_own": own_health, "health_cover_employer": employer,
               "health_floor": health_floor, "health_gap": round(max(health_floor - own_health, 0), 2),
               "rule_health": f"at least ₹{health_floor / 1e5:g} lakh of family cover of your own; employer cover ends when you leave",
               "dependants": data.get("profile", {}).get("dependants")}
        if not income_year:
            out["note"] = "No salary found in your bank statements, so the life-cover rule can't be worked out."
        return out

    def facts(self, intent: str, question: str, data: dict) -> dict:
        pols = data["policies"]
        if not pols:
            return {"note": "No policies yet: add a folder with policies.csv (the sample shows the columns)."}
        today = self._today()
        if intent == "renewals":
            days = 60
            m = re.search(r"(\d+)\s*days?|(next|this) month|(next|this) week", question.lower())
            if m:
                days = int(m.group(1)) if m.group(1) else (31 if m.group(2) else 7)
            end = (today + timedelta(days=days)).isoformat()
            due = sorted([p for p in pols if p["next_due"] and p["next_due"] <= end], key=lambda p: p["next_due"])
            return {"today": today.isoformat(), "window_days_count": days, "due": [
                {"policy": f"{TYPE_TEXT[p['type']]} ({p['insurer']})", "premium": p["premium"], "due": p["next_due"],
                 "days_left": (date.fromisoformat(p["next_due"]) - today).days,
                 "overdue": p["next_due"] < today.isoformat()} for p in due]} if due else {
                "today": today.isoformat(), "note": f"Nothing is due in the next {days} days."}
        if intent == "premiums":
            yearly = sum(p["premium"] * 12 / MONTHS[p["frequency"]] for p in pols if p["frequency"] in MONTHS)
            out = {"premiums_a_year": round(yearly, 2), "status": self.premium_status(data)}
            if data["income"]:
                out["share_of_income_pct"] = round(100 * yearly / (12 * data["income"]), 1)
            return out
        if intent == "cover_check":
            return self.cover(data)
        return {"policies": [{"kind": TYPE_TEXT[p["type"]], "insurer": p["insurer"], "cover": p["sum_assured"],
                              "premium": p["premium"], "every": p["frequency"], "next_due": p["next_due"] or "none",
                              "note": p["note"]} for p in pols]}

    # ---- masking ---------------------------------------------------------------------
    def build_vault(self, data: dict) -> Vault:
        v = self.base_vault(data)
        for p in data.get("policies", []):
            v.secret(p["policy_number"])
            v.token("ORG", p["insurer"])
            if p.get("nominee"):
                v.token("PERSON", p["nominee"])
        income_year = (data.get("income") or 0) * 12

        def yi(rupees: float) -> str:
            return f"{rupees / income_year:.2f} YI" if income_year else "unknown"

        def restore(text: str) -> str:
            return re.sub(r"(\d+(?:\.\d+)?)\s?YI\b",
                          lambda m: f"{m.group(0)} (≈ {lakh(float(m.group(1)) * income_year)})", text) if income_year else text

        v.convert = lambda text: rupees_in(text, yi)
        v.restore = restore
        v.yi = yi
        return v

    GENERIC = {"insurance", "general", "health", "life", "group", "cover", "company", "limited", "ltd", "the",
               "india", "assurance", "care", "star", "plus"}

    def _scrub(self, note: str, data: dict, v: Vault) -> str:
        """A policy note is free text: it can name the insurer or employer in part ("Ends if you leave Acme")
        or carry an amount ("IDV 5.2 lakh"). Known names, and each distinctive word of an insurer's name,
        become that insurer's token; amounts become YI; then the fixed patterns."""
        note = masking.replace_known(note, v)
        for p in data.get("policies", []):
            tok = v.token("ORG", p["insurer"])
            for word in re.findall(r"[A-Za-z][A-Za-z&'-]{2,}", p["insurer"]):
                if word.lower() not in self.GENERIC:
                    note = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", tok, note, flags=re.IGNORECASE)
        return masking.replace_patterns(v.convert(note))

    def masked_context(self, data: dict, v: Vault, question: str) -> str:
        yi = v.yi
        c = self.cover(data)
        prof = data.get("profile", {})
        lines = ["Units: YI = years of PERSON_1's take-home income. All amounts are in YI.",
                 f"PERSON_1: {prof.get('dependants', 'unknown')} dependant(s); loans outstanding "
                 f"{yi(sum(l['value'] for l in data.get('liabilities', [])))}.", "Policies:"]
        for p in data["policies"]:
            yearly = p["premium"] * 12 / MONTHS[p["frequency"]] if p["frequency"] in MONTHS else 0
            note = self._scrub(p["note"], data, v) if p["note"] else ""
            lines.append(f"- {TYPE_TEXT[p['type']]} with {v.token('ORG', p['insurer'])}: cover {yi(p['sum_assured'])}, "
                         f"premium {yi(yearly)} a year" + (f"; {note}" if note else ""))
        lines.append(f"Rule of thumb used here: life cover of {c['rule_life']} = {yi(c['life_cover_needed'])}.")
        return "\n".join(lines)

    def selftest(self, sample: dict) -> dict:
        self.today = date(2026, 12, 20)
        data = self.view(sample)
        checks = []
        r = self.facts("renewals", "What's due in the next 30 days?", data)
        due = [d["policy"] for d in r.get("due", [])]
        checks.append({"name": "Insurance: renewals coming up", "result": "pass" if len(due) == 2 else "fail",
                       "detail": "Due within 30 days of 20 Dec 2026: " + (", ".join(due) or "none")})
        st = {s["policy"]: s["status"] for s in self.premium_status(data)}
        paid = any(k.startswith("term life") and s == "paid" for k, s in st.items())
        checks.append({"name": "Insurance: premium found in the bank statement", "result": "pass" if paid else "fail",
                       "detail": "; ".join(f"{k}: {s}" for k, s in st.items())})
        vault = self.build_vault(data)
        for ident in sample.get("identifiers", []):
            vault.secret(str(ident))
        q = "Should Arjun Nair stay the nominee on policy 77889900 if I add a ₹50 lakh top-up?"
        masked = masking.mask_text(q, vault)
        leaks = masking.leak_check(masked + "\n" + self.masked_context(data, vault, q), vault, self.leak_extra)
        ok = "Arjun" not in masked and "77889900" not in masked and not leaks
        checks.append({"name": "Insurance: masking before anything leaves", "result": "pass" if ok else "fail",
                       "detail": f"Masked question: {masked}" + (f" Problems: {leaks}" if leaks else "")})
        self.today = None
        return {"checks": checks, "passed": all(c["result"] != "fail" for c in checks)}
