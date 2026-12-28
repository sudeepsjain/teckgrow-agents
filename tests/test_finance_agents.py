"""The Bills, Insurance and Tax agents: exact answers on the made-up sample, and edge cases.

Run with `pytest` where the tool is installed. No model is needed: these test the plain code that
computes every number. Routing with the real small model is checked by the tool's routing script.
"""
from __future__ import annotations

import importlib
import json
from datetime import date
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PKG = ROOT / "packages" / "finance-india"
pytest.importorskip("tgagent")


@pytest.fixture(scope="module")
def tg(tmp_path_factory):
    """The finance package installed in a throwaway home, with its sample records."""
    import os
    home = tmp_path_factory.mktemp("home")
    old = os.environ.get("TGAGENT_HOME")
    os.environ["TGAGENT_HOME"] = str(home)
    from tgagent import paths
    importlib.reload(paths)
    from tgagent import packages, connections, records, masking
    for m in (packages, records, connections):
        importlib.reload(m)
    paths.ensure()
    packages.install_from(PKG, lambda m, f=None: None, skip_requirements=True)
    sample = connections.sample_records("finance-india")

    class T:
        pass
    t = T()
    t.packages, t.masking, t.sample = packages, masking, sample

    def agent(aid, today=date(2026, 12, 20)):
        a = packages.load_agent(aid)
        if hasattr(type(a), "today"):
            a.today = today
        return a
    t.agent = agent

    def data(a, **override):
        d = {k: v for k, v in sample.items() if k in a.needs}
        d.update(override)
        return a.view(d)
    t.data = data
    yield t
    if old is None:
        os.environ.pop("TGAGENT_HOME", None)
    else:
        os.environ["TGAGENT_HOME"] = old


def txn(d, narration, amount, i=[0]):
    i[0] += 1
    return {"_id": f"t{i[0]}", "date": d, "narration": narration, "amount": amount, "_source": "test.csv"}


def salary(months):
    return [txn(f"2026-{m:02d}-01", f"NEFT CR-ACME SOFTWARE-SAL M{m}", 100000) for m in months]


# ---- the package as a whole -------------------------------------------------------------------
def test_manifest_lists_five_agents_and_the_new_connector():
    m = json.loads((PKG / "package.json").read_text(encoding="utf-8"))
    assert [a["id"] for a in m["agents"]] == ["portfolio", "cashflow", "bills", "insurance", "tax"]
    assert "insurance-policies" in {c["id"] for c in m["connectors"]}
    assert m["version"] == "0.4.0" and m["min_core"] == "0.4.0"
    for a in m["agents"]:                       # the v2 signature: every kind of data says why it's needed
        assert all(isinstance(n, dict) and n.get("purpose") for n in a["needs"]), a["id"]
        assert a["permissions"] == {"network": "none", "act": "never"}
    assert set(next(a for a in m["agents"] if a["id"] == "insurance")["settings"]) == {"life_multiple", "health_floor"}
    assert not (ROOT / "packages" / "movie-notes").exists()


def test_agents_get_only_what_they_declare(tg):
    bills, ins, tax = tg.agent("bills"), tg.agent("insurance"), tg.agent("tax")
    assert "holdings" not in bills.needs and "policies" not in bills.needs
    assert "holdings" not in ins.needs and "accounts" not in ins.needs
    assert "accounts" not in tax.needs and "assets" not in tax.needs


@pytest.mark.parametrize("aid", ["bills", "insurance", "tax"])
def test_every_intent_answers_and_snapshot_builds(tg, aid):
    a = tg.agent(aid)
    d = tg.data(a)
    for intent in a.intents:
        f = a.facts(intent, "", d)
        assert f and "note" not in f or f.get("note"), (intent, f)
        json.dumps(f, default=str)                       # explainable: plain values only
    snap = a.snapshot(d, d)
    assert snap["summary"] and snap["sections"]


@pytest.mark.parametrize("aid", ["bills", "insurance", "tax"])
def test_masked_context_passes_the_leak_check(tg, aid):
    a = tg.agent(aid)
    d = tg.data(a)
    v = a.build_vault(d)
    for ident in tg.sample["identifiers"]:
        v.secret(str(ident))
    ctx = a.masked_context(d, v, "")
    assert tg.masking.leak_check(ctx, v, a.leak_extra) == []
    for secret in ("Priya", "Rajesh", "Sunita", "Arjun", "77889900", "50100234567812", "ABCPN1234K", "Konkan",
                   "Lifeshield", "LifeShield", "CarePlus", "Acme", "Roadsafe", " lakh", "₹"):
        # the one amount allowed is Tax's unit, the public ₹1.25 lakh allowance
        assert secret not in ctx.replace("₹1.25 lakh", "E_UNIT"), secret


@pytest.mark.parametrize("aid", ["bills", "insurance", "tax"])
def test_empty_data_gives_a_plain_note(tg, aid):
    a = tg.agent(aid)
    d = a.view({k: [] for k in a.needs})
    for intent in a.intents:
        f = a.facts(intent, "", d)
        assert "note" in f, (intent, f)


# ---- Bills and subscriptions ------------------------------------------------------------------
def test_bills_finds_every_regular_payment_in_the_sample(tg):
    a = tg.agent("bills")
    items = {i["payee"]: i for i in tg.data(a)["recurring"]["items"]}
    assert set(items) == {"Rajesh Kulkarni Rent", "Konkancard", "EMI Car Loan", "Western Ghats MF SIP",
                          "Sahyadri MF SIP", "Malabar MF SIP", "Kidzone Play School Fees", "Sunita Pawar Salary",
                          "Mahapower Electricity", "Ironhouse Gym", "Streamflix Subscription",
                          "Airwave Mobile Recharge", "Lifeshield Insurance"}
    assert items["Lifeshield Insurance"]["every"] == "yearly" and items["Lifeshield Insurance"]["next_due"] == "2027-10-09"
    assert items["Rajesh Kulkarni Rent"]["usual_day"] == 2 and items["Rajesh Kulkarni Rent"]["typical"] == 45000
    # day-to-day spending is never a "bill", however often it happens
    assert not any(k.startswith(("Freshmart", "Udupi", "Highway", "Wellness", "ATM")) for k in items)


def test_bills_committed_total_and_share_of_income(tg):
    a = tg.agent("bills")
    f = a.facts("committed", "", tg.data(a))
    assert f["monthly_total"] == 112228 and f["essential_total"] == 79779 and f["sip_total"] == 30000
    assert f["share_of_income_pct"] == 60.7
    assert "card bills" in f["note_card_bills"].lower()


def test_bills_notices_the_electricity_rise_but_not_the_card_bill(tg):
    a = tg.agent("bills")
    f = a.facts("changes", "", tg.data(a))
    assert f["changes"] == [{"payee": "Mahapower Electricity", "from": 2180.0, "to": 3420.0, "change_pct": 57,
                             "on": "2026-11-12"}]


def test_bills_subscriptions_and_yearly_cost(tg):
    a = tg.agent("bills")
    f = a.facts("subscriptions", "", tg.data(a))
    assert {s["payee"]: s["yearly_cost"] for s in f["subscriptions"]} == {"Ironhouse Gym": 21600, "Streamflix Subscription": 7788}
    assert f["yearly_total"] == 29388


def test_bills_upcoming_counts_from_today_and_reads_the_window(tg):
    a = tg.agent("bills", today=date(2026, 12, 20))
    d = tg.data(a)
    week = a.facts("upcoming", "What bills are due next week?", d)
    assert week["window"] == "the next 7 days" and week["due"] == []            # nothing between 21 and 27 Dec
    two = a.facts("upcoming", "Which bills are due in the next two weeks?", d)
    assert [x["payee"] for x in two["due"]] == ["Rajesh Kulkarni Rent"]              # 2 Jan; the help's pay is on the 4th
    assert two["due"][0]["due"] == "2027-01-02" and "expected" in two["note_dates"]
    days = a.facts("upcoming", "anything in the next 20 days?", d)
    assert days["window"] == "the next 20 days" and [x["due"] for x in days["due"]] == [
        "2027-01-02", "2027-01-04", "2027-01-05", "2027-01-05", "2027-01-06", "2027-01-06", "2027-01-07", "2027-01-09"]
    a.today = date(2026, 11, 29)
    soon = a.facts("upcoming", "next week", tg.data(a))
    assert [x["payee"] for x in soon["due"]] == ["Rajesh Kulkarni Rent", "Sunita Pawar Salary", "Western Ghats MF SIP",
                                                 "Sahyadri MF SIP", "Kidzone Play School Fees", "Malabar MF SIP"]
    assert "note_dates" not in soon


def test_bills_missed_payment(tg):
    a = tg.agent("bills")
    t = salary([9, 10, 11]) + [txn("2026-09-05", "NACH DR-BROADLINK FIBRE-INTERNET", -999),
                               txn("2026-10-05", "NACH DR-BROADLINK FIBRE-INTERNET", -999),
                               txn("2026-11-20", "UPI-CORNER SHOP-GROCERIES", -300)]
    f = a.facts("missed", "", a.view({"transactions": t, "profile": []}))
    assert [m["payee"] for m in f["missed"]] == ["Broadlink Fibre Internet"]
    # not missed yet if its usual day hasn't come
    t2 = t[:-1] + [txn("2026-11-03", "UPI-CORNER SHOP-GROCERIES", -300)]
    f2 = a.facts("missed", "", a.view({"transactions": t2, "profile": []}))
    assert "note" in f2


def test_bills_price_drop_and_rules(tg):
    from importlib import import_module
    a = tg.agent("bills")
    rec = import_module(type(a).__module__.rsplit(".", 2)[0] + ".lib.recurring")
    t = [txn("2026-09-10", "SI TUNEWAVE MUSIC SUBSCRIPTION", -199), txn("2026-10-10", "SI TUNEWAVE MUSIC SUBSCRIPTION", -199),
         txn("2026-11-10", "SI TUNEWAVE MUSIC SUBSCRIPTION", -99),
         # a one-off big purchase from the same shop twice isn't a bill (amounts too far apart)
         txn("2026-09-15", "UPI-GADGET HUB-gadget@okbank", -2000), txn("2026-10-15", "UPI-GADGET HUB-gadget@okbank", -45000),
         # paid four times a month: day-to-day, not a bill
         *[txn(f"2026-{m:02d}-{d:02d}", "UPI-TEA STALL-tea@okbank", -50) for m in (9, 10) for d in (3, 9, 16, 23)]]
    items = {i["payee"]: i for i in rec.find(t)["items"]}
    assert list(items) == ["Tunewave Music Subscription"]
    assert items["Tunewave Music Subscription"]["change"]["change_pct"] == -50
    assert rec.payee("UPI-RAJESH KULKARNI-rajesh.k@okbank-RENT SEP26") == "Rajesh Kulkarni Rent"
    assert rec.payee("ACH D- WESTERN GHATS MF-SIP-1029384756") == "Western Ghats MF SIP"
    assert rec.payee("NACH DR-LIFESHIELD INSURANCE-POLICY 77889900") == "Lifeshield Insurance"
    assert rec.next_after({"every": "monthly", "usual_day": 31, "next_due": ""}, date(2027, 2, 1)) == date(2027, 2, 28)


# ---- Insurance --------------------------------------------------------------------------------
def test_insurance_renewals_window_and_overdue(tg):
    a = tg.agent("insurance", today=date(2026, 12, 20))
    d = tg.data(a)
    f = a.facts("renewals", "What's due in the next 30 days?", d)
    assert [(x["policy"], x["days_left"]) for x in f["due"]] == [("vehicle (Roadsafe General)", 14), ("health (CarePlus Health)", 26)]
    assert "Nothing is due" in a.facts("renewals", "due this week?", d)["note"]
    a.today = date(2027, 1, 10)
    late = a.facts("renewals", "", tg.data(a))["due"]
    assert late[0]["policy"].startswith("vehicle") and late[0]["overdue"] and late[0]["days_left"] == -7


def test_insurance_premiums_paid_and_yearly_cost(tg):
    a = tg.agent("insurance")
    f = a.facts("premiums", "", tg.data(a))
    assert f["premiums_a_year"] == 56700 and f["share_of_income_pct"] == 2.6
    st = {s["policy"]: s for s in f["status"]}
    assert st["term life (LifeShield Insurance)"]["status"] == "paid" and st["term life (LifeShield Insurance)"]["paid_on"] == "2026-10-09"
    assert st["health (CarePlus Health)"]["status"] == "outside statements"


def test_insurance_premium_not_found_when_due_inside_the_statements(tg):
    a = tg.agent("insurance")
    pol = [dict(p) for p in tg.sample["policies"]]
    for p in pol:
        if p["type"] == "vehicle":
            p["next_due"] = "2027-10-20"              # so the last one was due on 20 Oct 2026, inside the statements
    st = {s["policy"]: s for s in a.facts("premiums", "", tg.data(a, policies=pol))["status"]}
    assert st["vehicle (Roadsafe General)"]["status"] == "not found" and st["vehicle (Roadsafe General)"]["due_was"] == "2026-10-20"


def test_insurance_cover_check(tg):
    a = tg.agent("insurance")
    f = a.facts("cover_check", "", tg.data(a))
    assert f["life_cover"] == 15_000_000 and f["life_cover_needed"] == 22_820_000 and f["life_gap"] == 7_820_000
    assert f["life_cover_years_of_income_x"] == 6.8
    assert f["health_cover_own"] == 1_000_000 and f["health_cover_employer"] == 500_000 and f["health_gap"] == 0
    no_pay = a.facts("cover_check", "", tg.data(a, transactions=[]))
    assert "No salary" in no_pay["note"]


def test_insurance_masking_hides_policy_numbers_nominees_and_insurers(tg):
    a = tg.agent("insurance")
    d = tg.data(a)
    v = a.build_vault(d)
    q = "Should Arjun Nair stay nominee on 77889900 with LifeShield Insurance if I add ₹50 lakh of cover?"
    masked = tg.masking.mask_text(q, v, use_slm=False)
    assert "Arjun" not in masked and "77889900" not in masked and "LifeShield" not in masked
    assert "YI" in masked                               # ₹50 lakh became years of income
    ctx = a.masked_context(d, v, q)
    assert "LifeShield" not in ctx and "CarePlus" not in ctx and "ORG_" in ctx
    assert "(≈ ₹" in v.restore("about 2.25 YI")


@pytest.mark.parametrize("bad, message", [
    ("type,insurer,policy_number,insured,sum_assured,premium,frequency,next_due\nlife,X,1,Me,1,1,yearly,2027-01-01", "type 'life'"),
    ("type,insurer,policy_number,insured,sum_assured,premium,frequency,next_due\nhealth,X,1,Me,1,1,weekly,2027-01-01", "frequency 'weekly'"),
    ("type,insurer,policy_number,insured,sum_assured,premium,frequency,next_due\nhealth,X,1,Me,1,1,yearly,15/01/2027", "isn't a date"),
    ("type,insurer,premium\nhealth,X,1", "needs the columns"),
    ("type,insurer,policy_number,insured,sum_assured,premium,frequency,next_due\n", "no policies"),
])
def test_policies_connector_refuses_bad_files(tg, tmp_path, bad, message):
    _, mod = tg.packages.connector_module("insurance-policies")
    f = tmp_path / "policies.csv"
    f.write_text(bad, encoding="utf-8")
    with pytest.raises(Exception, match=message):
        mod.parse(f)
    assert mod.detect(f) and not mod.detect(tmp_path / "manual_assets.csv")


# ---- Tax (India) ------------------------------------------------------------------------------
def test_tax_80c_from_the_sample(tg):
    a = tg.agent("tax")
    f = a.facts("deductions_80c", "", tg.data(a))
    assert f["financial_year"] == "FY 2026-27" and f["evidence_up_to"] == "2026-11-28"
    assert f["section_80c"] == {"elss": 10000, "life_insurance": 24000, "epf": 57600, "used": 91600,
                                "limit": 150000, "room_left": 58400}
    # the planted gap: November's ELSS SIP left the bank but no units arrived
    assert f["elss_debits_without_units"] == [{"date": "2026-11-06", "amount": 5000.0}]
    assert "old regime" in f["note_regime"] and "Finance Act 2024" in f["rules"]


def test_tax_80d_counts_health_premiums_and_lists_those_due(tg):
    a = tg.agent("tax")
    f = a.facts("health_80d", "", tg.data(a))
    assert f["section_80d"]["health_premiums_paid"] == 0
    assert f["section_80d"]["due_later_this_year"] == [{"insurer": "CarePlus Health", "premium": 18500.0, "due": "2027-01-15"}]
    paid = tg.sample["transactions"] + [txn("2026-07-15", "NACH DR-CAREPLUS HEALTH-CPH", -18500)]
    f2 = a.facts("health_80d", "", tg.data(a, transactions=paid))
    assert f2["section_80d"]["health_premiums_paid"] == 18500


def test_tax_year_boundaries_and_missing_epf(tg):
    from importlib import import_module
    a = tg.agent("tax")
    tx = import_module(type(a).__module__.rsplit(".", 2)[0] + ".lib.tax")
    assert tx.fy(date(2027, 3, 31)) == (date(2026, 4, 1), date(2027, 3, 31))
    assert tx.fy(date(2027, 4, 1)) == (date(2027, 4, 1), date(2028, 3, 31))
    assert tx.months_elapsed(date(2026, 4, 1), date(2026, 4, 30)) == 1
    # a premium paid in March belongs to the year before
    t = [txn("2026-03-30", "NACH DR-LIFESHIELD INSURANCE-POLICY", -24000), txn("2026-04-02", "NEFT CR-ACME-SAL APR", 100000)]
    d = tx.deductions(t, [], [], {}, [], date(2026, 4, 2))
    assert d["section_80c"]["life_insurance"] == 0 and d["section_80c"]["epf"] is None and "epf_employee_monthly" in d["note_epf"]


def test_tax_capital_gains_and_harvest(tg):
    a = tg.agent("tax")
    d = tg.data(a)
    g = a.facts("capital_gains", "", d)
    by = g["unrealised_gain_by_tax_type"]
    assert round(by["equity"]) == 1_345_676 and round(by["debt"]) == 95_100 and round(by["listed_other"]) == 46_400
    assert round(g["total_unrealised_gain"]) == 1_345_676 + 95_100 + 46_400
    assert g["holdings"][0] == {"name": "Infosys", "taxed_as": "equity", "unrealised_gain": 497400.0, "gain_pct": 29.2,
                                "tax_if_sold_alone": 46550.0}                         # (4,97,400 − 1,25,000) × 12.5%
    assert "Nothing has been sold" in g["note_unrealised"]
    assert "tax_if_sold_alone" not in next(h for h in g["holdings"] if h["taxed_as"] == "debt")
    assert "section_80d" in a.facts("deductions_80c", "", d)
    assert round(g["tax_if_all_equity_sold"]) == round((1_345_676 - 125_000) * 0.125)
    h = a.facts("harvest", "", d)
    assert h["harvest_up_to"] == 125000 and "already realised" in h["note_harvest"]
    small = [{**x, "cost": x["value"] - 1000} if x.get("cost") else x for x in tg.sample["holdings"]]
    assert round(a.facts("harvest", "", tg.data(a, holdings=small))["harvest_up_to"]) == 8000   # 8 equity holdings × ₹1,000


def test_tax_units_restore_to_rupees(tg):
    a = tg.agent("tax")
    v = a.build_vault(tg.data(a))
    assert v.convert("₹2.5 lakh") == "2.000 E"
    assert v.restore("about 2.000 E") == "about 2.000 E (≈ ₹2.5 lakh)"
