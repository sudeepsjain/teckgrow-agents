"""Tax (India): 80C and 80D so far this financial year, and capital gains if you sold.

Reads bank transactions, your mutual fund statement (holdings and purchases), broker holdings,
policies and your profile. The tax rules are in lib/tax.py, dated; every answer says which rules
it used. For hard questions (old or new regime, whether to sell), amounts go to the large model
in E, multiples of the ₹1.25 lakh yearly allowance for long-term equity gains.
"""
from __future__ import annotations

import re
from datetime import date

from tgagent import masking
from tgagent.masking import Vault

from ..lib import tax
from ..lib.common import PREFIX, FinanceAgent, day_text, lakh2 as lakh, rupees_in, shape

E = tax.RULES["ltcg_equity_exempt"]


class Agent(FinanceAgent):
    name = "Tax (India)"
    data_description = ("income-tax deductions (80C, 80D) and capital gains on your investments, with India's tax "
                        "rules and limits built in, so looking up a limit or the tax on a sale is routine")
    intents = {
        "deductions_80c": "80C so far this financial year: ELSS, life insurance, EPF, and the room left",
        "health_80d": "80D health insurance premiums",
        "capital_gains": "unrealised gains on shares and funds, and how much tax you would pay if you sold them",
        "harvest": "how much long-term gain you can take tax-free this year (the yearly tax-free allowance)",
    }
    routing_hints = ["Questions about income tax, 80C, 80D, ELSS for tax, capital gains or tax on selling belong "
                     "to the tax agent."]
    escalate = r"\b(old (tax )?regime|new (tax )?regime|which regime|should i (sell|book|redeem|harvest)|save (more )?tax|itr|advance tax)\b"
    llm_instructions = (
        "The person is in India. Amounts are in E, multiples of the ₹1.25 lakh yearly tax-free allowance for "
        "long-term equity gains: keep E units exactly. Say which rules you assume and that a chartered accountant "
        "should confirm. Don't tell the person what to buy or sell.")
    routing_tests = [("How much 80C have I used this year?", "routine"),
                     ("What tax would I pay if I sold my shares?", "routine"),
                     ("Should I choose the old or the new tax regime?", "hard")]
    examples = ["How much of my 80C limit have I used this year?", "What are my unrealised capital gains?",
                "How much long-term gain can I take tax-free this year?", "Have I claimed anything under 80D?"]
    stale_days = 75
    explain_style = "Copy rupee amounts with their ₹ sign and 'lakh' exactly as given, including two decimals such as ₹1.25 lakh."

    def format_value(self, path: str, v) -> str:
        if isinstance(v, (int, float)) and not isinstance(v, bool) and "pct" not in path.lower() \
                and not path.lower().endswith(("_count", "days_left")):
            return lakh(v)
        return super().format_value(path, v)

    def view(self, data: dict) -> dict:
        s, _ = shape(data)
        s.setdefault("policies", [])
        # deductions are counted up to the newest bank statement (holdings carry their own dates)
        dates = [t["date"] for t in s["transactions"]] or [h["as_of"] for h in s["holdings"]]
        s["as_of"] = date.fromisoformat(max(dates)) if dates else date.today()
        return s

    def snapshot(self, rows: dict, totals: dict) -> dict:
        d = self.deductions(totals)
        c = d["section_80c"]
        g = tax.gains(totals["holdings"], totals.get("sip_purchases", []))
        held = [{**h, "gain": round(h["value"] - h["cost"], 2)} for h in rows["holdings"] if h.get("cost")]
        return {"summary": [["80C so far", f"{lakh(c['used'])} of {lakh(c['limit'])} ({d['financial_year']})"],
                            ["Equity gains, unrealised", lakh(g["by_tax_type"].get("equity", {}).get("gain", 0))],
                            ["Rules", tax.RULES["as_of"]]],
                "sections": [{"title": "Holdings with a cost", "type": "holdings",
                              "rows": sorted(held, key=lambda h: -h["gain"]),
                              "note": "Gains are value minus cost. Correct a value or cost on the Portfolio agent's page.",
                              "columns": [["name", "Name"], ["cost", "Cost", "money"], ["value", "Value", "money"],
                                          ["gain", "Gain", "money"], ["as_of", "As of"]]}]}

    def deductions(self, data: dict) -> dict:
        return tax.deductions(data["transactions"], data.get("sip_purchases", []), data["holdings"],
                              data.get("profile", {}), data["policies"], data["as_of"])

    def facts(self, intent: str, question: str, data: dict) -> dict:
        if intent in ("capital_gains", "harvest"):
            if not data["holdings"]:
                return {"note": "No holdings yet: add your CAS or a broker holdings export."}
            g = tax.gains(data["holdings"], data.get("sip_purchases", []))
            if intent == "harvest":
                return {k: g[k] for k in ("equity_long_term_if_sold", "tax_free_allowance", "harvest_up_to",
                                          "note_harvest", "note_dates", "rules")}
            # plain names: the small model must read these as gains you'd make if you sold, not as realised
            return {
                "total_unrealised_gain": round(sum(b["gain"] for b in g["by_tax_type"].values()), 2),
                "unrealised_gain_by_tax_type": {k: b["gain"] for k, b in g["by_tax_type"].items()},
                "holdings": [{"name": h["name"], "taxed_as": h["taxed_as"], "unrealised_gain": h["gain"],
                              "gain_pct": h["gain_pct"], **({"tax_if_sold_alone": h["tax_if_sold_alone"]}
                                                            if "tax_if_sold_alone" in h else {})} for h in g["holdings"]],
                "tax_if_all_equity_sold": g["tax_if_all_equity_sold"],
                "note_unrealised": "Unrealised: the gain you would make if you sold today. Nothing has been sold.",
                "note_sold_alone": "tax_if_sold_alone assumes the holding is long-term, nothing else is sold this "
                                   "year, and the ₹1.25 lakh allowance is used on it.",
                "note_dates": g["note_dates"], "note_debt": g["note_debt"], "rules": g["rules"]}
        if not data["transactions"] and not data.get("sip_purchases"):
            return {"note": "No bank statements or mutual fund statement yet: add them to see 80C and 80D evidence."}
        d = self.deductions(data)
        if intent == "health_80d":
            return {k: d[k] for k in ("financial_year", "evidence_up_to", "section_80d", "note_regime", "rules")}
        out = {k: v for k, v in d.items() if v is not None}       # 80D too: the router may pick either topic
        if not d["elss_debits_without_units"]:
            out.pop("elss_debits_without_units")
        return out

    def build_vault(self, data: dict) -> Vault:
        v = self.base_vault(data)
        for p in data.get("policies", []):
            v.secret(p.get("policy_number"))

        def e(rupees: float) -> str:
            return f"{round(rupees / E, 3) + 0.0:.3f} E"

        def restore(text: str) -> str:
            return re.sub(r"(\d+(?:\.\d+)?)\s?E\b", lambda m: f"{m.group(0)} (≈ {lakh(float(m.group(1)) * E)})", text)

        v.convert = lambda text: rupees_in(text, e)
        v.restore = restore
        v.e = e
        return v

    def masked_context(self, data: dict, v: Vault, question: str) -> str:
        e = v.e
        d = self.deductions(data)
        c = d["section_80c"]
        lines = ["Units: E = ₹1.25 lakh, the yearly tax-free allowance for long-term equity gains. Amounts are in E.",
                 f"Tax rules assumed: {tax.RULES['as_of']}.",
                 f"{tax.fy_words(data['as_of'])[0].upper() + tax.fy_words(data['as_of'])[1:]}, evidence up to {day_text(d['evidence_up_to'])}.",
                 f"80C so far: ELSS {e(c['elss'])}, life insurance {e(c['life_insurance'])}, "
                 f"EPF {e(c['epf']) if c['epf'] is not None else 'unknown'}; limit {e(c['limit'])}.",
                 f"80D health premiums paid this year: {e(d['section_80d']['health_premiums_paid'])}; "
                 f"due later this year: {len(d['section_80d']['due_later_this_year'])} premium(s)."]
        if data["holdings"]:
            g = tax.gains(data["holdings"], data.get("sip_purchases", []))
            lines.append("Unrealised gains by tax type: " + ", ".join(
                f"{k} {e(b['gain'])} (short-term part known {e(b['short_term_known'])})" for k, b in g["by_tax_type"].items()) + ".")
            for h in g["holdings"][:8]:
                kind = next((x["kind"] for x in data["holdings"] if x["name"] == h["name"]), "")
                label = v.token(PREFIX[kind], h["name"]) if kind in PREFIX else h["name"]
                lines.append(f"- {label}: {h['taxed_as']}, gain {e(h['gain'])} ({h['gain_pct']}%)")
            lines.append(g["note_dates"])
        return "\n".join(lines)

    def selftest(self, sample: dict) -> dict:
        data = self.view(sample)
        d = self.deductions(data)
        c = d["section_80c"]
        ok = c["elss"] > 0 and c["life_insurance"] > 0
        checks = [{"name": "Tax: 80C evidence from statements", "result": "pass" if ok else "fail",
                   "detail": f"{d['financial_year']}: ELSS {lakh(c['elss'])}, life insurance {lakh(c['life_insurance'])}, "
                             f"EPF {lakh(c['epf'] or 0)}; room left {lakh(c['room_left'])}."}]
        g = tax.gains(data["holdings"], data.get("sip_purchases", []))
        checks.append({"name": "Tax: capital gains worked out", "result": "pass" if g["by_tax_type"].get("equity") else "fail",
                       "detail": f"Equity gains {lakh(g['by_tax_type'].get('equity', {}).get('gain', 0))}; "
                                 f"tax-free allowance used up to {lakh(g['harvest_up_to'])}."})
        vault = self.build_vault(data)
        for ident in sample.get("identifiers", []):
            vault.secret(str(ident))
        q = "Should I sell ₹3 lakh of Infosys before March, or switch to the old regime?"
        masked = masking.mask_text(q, vault)
        leaks = masking.leak_check(masked + "\n" + self.masked_context(data, vault, q), vault, self.leak_extra)
        checks.append({"name": "Tax: masking before anything leaves",
                       "result": "pass" if "Infosys" not in masked and not leaks else "fail",
                       "detail": f"Masked question: {masked}" + (f" Problems: {leaks}" if leaks else "")})
        return {"checks": checks, "passed": all(c["result"] != "fail" for c in checks)}
