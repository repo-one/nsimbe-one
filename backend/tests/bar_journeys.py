"""The Day 3 bar journeys A, B and C walked through the API (shared by the Day 3 and 4 bar tests).

`walk_abc(env)` logs the demo actors of the Day 3 plan table in as themselves and walks scenario A
(purchase order to supplier payment), B (contractor timesheet to payment) and C (customer invoice
with retention to receipt) through the HTTP API of a seeded database. Every figure, identifier,
date and journal line is read from the frozen bar YAML
(docs/financial-rules/bar/scenario-{A,B,C}.yaml) at run time; nothing is copied here.

The result is a dict of every response the tests need (`a_*`, `b_*`, `c_*`), plus `env`, `company`,
`clients` and the two readers `ledger(code, **params)` and `journal(id)`.
"""

import re
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import yaml

API = "/api/v1"
BAR = Path(__file__).resolve().parents[2] / "docs" / "financial-rules" / "bar"


def load(letter: str) -> dict:
    return yaml.safe_load((BAR / f"scenario-{letter}.yaml").read_text(encoding="utf-8"))


A, B, C = load("A"), load("B"), load("C")


def journals_of(scenario: dict) -> dict[str, dict]:
    return {journal["id"]: journal for journal in scenario["expected"]["journals"]}


def centi(value) -> int:
    return int((Decimal(str(value)) * 100).to_integral_value())


def ok(response, status: int = 200):
    assert response.status_code == status, response.text
    return response.json()


def walk_abc(env) -> dict:
    """Walk A, B and C through the API once and return every response the bar tests read."""
    clients = {name: env.client(name) for name in (
        "hannah.doyle", "james.holloway", "michael.brennan", "sophie.hartley",
        "richard.ashworth", "harriet.lowe", "emma.whitfield",
    )}  # fmt: skip
    company = env.company_ids[A["entity"]]
    out: dict = {"env": env, "company": company, "clients": clients}

    def get(user, path, **params):
        return clients[user].get(f"{API}{path}", params={"company_id": company, **params})

    def post(user, path, body=None, status=200):
        return ok(clients[user].post(f"{API}{path}", json=body), status)

    # ---- A: PO -> GRN -> invoice with match -> approve -> batch -> approve -> release -------
    inputs = A["inputs"]
    po_in = inputs["purchase_order"]
    po_line = po_in["lines"][0]
    party = inputs["supplier"]["code"]
    out["a_supplier"] = ok(get("sophie.hartley", "/suppliers", search=party))["items"][0]
    po = post(
        "hannah.doyle",
        "/purchase-orders",
        {
            "company_id": company,
            "supplier_code": party,
            "order_date": po_in["date"],
            "number": po_in["id"],
            "lines": [
                {
                    "description": po_line["description"],
                    "account_code": "5100",
                    "project_code": inputs["project"]["code"],
                    "quantity_centi": centi(po_line["quantity_tonnes"]),
                    "unit": "tonne",
                    "unit_price_minor": po_line["unit_price_minor"],
                }
            ],
        },
        201,
    )
    out["a_po_draft"] = po
    post("hannah.doyle", f"/purchase-orders/{po['id']}/submit")
    out["a_po_self_approve"] = clients["hannah.doyle"].post(
        f"{API}/purchase-orders/{po['id']}/approve"
    )
    out["a_po"] = post("james.holloway", f"/purchase-orders/{po['id']}/approve")
    grn_in = inputs["goods_received"]
    out["a_grn"] = post(
        "michael.brennan",
        f"/purchase-orders/{po['id']}/goods-receipts",
        {
            "receipt_date": grn_in["date"],
            "number": grn_in["id"],
            "lines": [
                {"line_number": 1, "quantity_received_centi": centi(grn_in["quantity_tonnes"])}
            ],
        },
        201,
    )
    inv_in = inputs["supplier_invoice"]
    out["a_invoice_draft"] = post(
        "sophie.hartley",
        "/supplier-invoices",
        {
            "company_id": company,
            "counterparty_code": party,
            "supplier_invoice_number": inv_in["id"],
            "invoice_date": inv_in["date"],
            "purchase_order_id": po["id"],
            "lines": [
                {
                    "description": po_line["description"],
                    "account_code": "5100",
                    "project_code": inputs["project"]["code"],
                    "purchase_order_line_id": po["lines"][0]["id"],
                    "quantity_centi": centi(inv_in["quantity_tonnes"]),
                    "unit_price_minor": inv_in["unit_price_minor"],
                }
            ],
        },
        201,
    )
    invoice_id = out["a_invoice_draft"]["id"]
    out["a_invoice_submitted"] = post("sophie.hartley", f"/supplier-invoices/{invoice_id}/submit")
    out["a_invoice_self_approve"] = clients["sophie.hartley"].post(
        f"{API}/supplier-invoices/{invoice_id}/approve"
    )
    out["a_invoice"] = post("james.holloway", f"/supplier-invoices/{invoice_id}/approve")
    pay = inputs["payment"]
    out["a_proposal"] = ok(
        get(
            "sophie.hartley",
            "/payment-batches/proposal",
            payment_date=pay["date"],
            due_by="2026-12-31",
        )
    )
    batch = post(
        "sophie.hartley",
        "/payment-batches",
        {
            "company_id": company,
            "payment_date": pay["date"],
            "bank_account_code": pay["from_account"],
            "payments": [
                {
                    "counterparty_code": party,
                    "payment_number": pay["id"],
                    "invoice_ids": [invoice_id],
                }
            ],
        },
        201,
    )
    out["a_batch_draft"] = batch
    post("sophie.hartley", f"/payment-batches/{batch['id']}/submit")
    out["a_batch_creator_approve"] = clients["sophie.hartley"].post(
        f"{API}/payment-batches/{batch['id']}/approve"
    )
    out["a_batch_approved"] = post("richard.ashworth", f"/payment-batches/{batch['id']}/approve")
    out["a_release_by_creator"] = clients["sophie.hartley"].post(
        f"{API}/payment-batches/{batch['id']}/release"
    )
    out["a_release_by_approver"] = clients["richard.ashworth"].post(
        f"{API}/payment-batches/{batch['id']}/release"
    )
    out["a_batch"] = post("harriet.lowe", f"/payment-batches/{batch['id']}/release")
    out["a_po_after"] = ok(clients["hannah.doyle"].get(f"{API}/purchase-orders/{po['id']}"))
    out["a_supplier_after"] = ok(
        clients["sophie.hartley"].get(f"{API}/suppliers/{out['a_supplier']['id']}")
    )
    out["a_invoice_after"] = ok(
        clients["sophie.hartley"].get(f"{API}/supplier-invoices/{invoice_id}")
    )

    # ---- B: timesheet -> approve 140/20 -> self-bill -> approve -> pay ------------------------
    b = B["inputs"]
    contractor = b["contractor"]["code"]
    assignment = ok(get("hannah.doyle", "/contractor-assignments", search=b["assignment"]["id"]))[
        "items"
    ][0]
    out["b_assignment"] = assignment
    start = date.fromisoformat(b["timesheet"]["period_start"])
    weeks = [start + timedelta(days=7 * n) for n in range(b["timesheet"]["weeks"])]
    per_week = centi(b["hours_submitted"]) // len(weeks)
    disputed_week = date.fromisoformat(re.search(r"\d{4}-\d{2}-\d{2}", b["dispute_reason"]).group())
    disputed = centi(b["hours_disputed"])
    sheet = post(
        "hannah.doyle",
        "/timesheets",
        {
            "company_id": company,
            "assignment_id": assignment["id"],
            "period_start": b["timesheet"]["period_start"],
            "period_end": b["timesheet"]["period_end"],
            "submitted_date": b["timesheet"]["submitted_date"],
            "number": b["timesheet"]["id"],
            "lines": [{"week_start": w.isoformat(), "hours_centi": per_week} for w in weeks],
        },
        201,
    )
    out["b_sheet_draft"] = sheet
    lines = [
        {
            "line_id": line["id"],
            "hours_approved_centi": per_week
            - (disputed if date.fromisoformat(line["week_start"]) == disputed_week else 0),
        }
        for line in sheet["lines"]
    ]
    out["b_recorder_approve"] = clients["hannah.doyle"].post(
        f"{API}/timesheets/{sheet['id']}/approve",
        json={"lines": lines, "dispute_reason": b["dispute_reason"]},
    )
    out["b_other_approve"] = clients["james.holloway"].post(
        f"{API}/timesheets/{sheet['id']}/approve",
        json={"lines": lines, "dispute_reason": b["dispute_reason"]},
    )
    out["b_no_reason"] = clients["michael.brennan"].post(
        f"{API}/timesheets/{sheet['id']}/approve", json={"lines": lines}
    )
    out["b_sheet"] = post(
        "michael.brennan",
        f"/timesheets/{sheet['id']}/approve",
        {"lines": lines, "dispute_reason": b["dispute_reason"]},
    )
    out["b_ledger_5200_before"] = ok(get("richard.ashworth", "/ledger", account_code="5200"))
    out["b_approver_self_bill"] = clients["michael.brennan"].post(
        f"{API}/timesheets/{sheet['id']}/self-bill",
        json={"invoice_date": b["approval_date"]},
    )
    doc = b["payable_document"]
    out["b_bill_draft"] = post(
        "sophie.hartley",
        f"/timesheets/{sheet['id']}/self-bill",
        {"invoice_date": doc["date"], "number": doc["id"]},
        201,
    )
    bill_id = out["b_bill_draft"]["id"]
    post("sophie.hartley", f"/supplier-invoices/{bill_id}/submit")
    out["b_bill_preparer_approve"] = clients["sophie.hartley"].post(
        f"{API}/supplier-invoices/{bill_id}/approve"
    )
    out["b_bill"] = post("james.holloway", f"/supplier-invoices/{bill_id}/approve")
    pay_b = b["payment"]
    batch_b = post(
        "sophie.hartley",
        "/payment-batches",
        {
            "company_id": company,
            "payment_date": pay_b["date"],
            "bank_account_code": pay_b["from_account"],
            "payments": [
                {
                    "counterparty_code": contractor,
                    "payment_number": pay_b["id"],
                    "invoice_ids": [bill_id],
                }
            ],
        },
        201,
    )
    post("sophie.hartley", f"/payment-batches/{batch_b['id']}/submit")
    post("richard.ashworth", f"/payment-batches/{batch_b['id']}/approve")
    out["b_batch"] = post("harriet.lowe", f"/payment-batches/{batch_b['id']}/release")
    out["b_contractor"] = ok(
        clients["hannah.doyle"].get(f"{API}/contractors/{assignment['contractor']['id']}")
    )
    out["b_sheet_after"] = ok(clients["hannah.doyle"].get(f"{API}/timesheets/{sheet['id']}"))

    # ---- C: invoice with retention -> approve -> receipt allocated -> approve -----------------
    c = C["inputs"]
    customer = c["customer"]["code"]
    inv_c = c["invoice"]
    out["c_invoice_draft"] = post(
        "emma.whitfield",
        "/customer-invoices",
        {
            "company_id": company,
            "customer_code": customer,
            "invoice_date": inv_c["gl_date"],
            "project_code": c["project"]["code"],
            "contract_reference": c["project"]["contract"],
            "description": inv_c["description"],
            "retention_rate": c["retention"]["rate_pct"],
            "number": inv_c["id"],
            "lines": [
                {
                    "description": inv_c["description"],
                    "project_code": c["project"]["code"],
                    "amount_minor": inv_c["gross_value_minor"],
                }
            ],
        },
        201,
    )
    cid = out["c_invoice_draft"]["id"]
    post("emma.whitfield", f"/customer-invoices/{cid}/submit")
    out["c_preparer_approve"] = clients["emma.whitfield"].post(
        f"{API}/customer-invoices/{cid}/approve"
    )
    out["c_invoice"] = post("james.holloway", f"/customer-invoices/{cid}/approve")
    rec = c["receipt"]
    receipt = post(
        "emma.whitfield",
        "/customer-receipts",
        {
            "company_id": company,
            "customer_code": customer,
            "receipt_date": rec["date"],
            "amount_minor": rec["amount_minor"],
            "currency_code": C["functional_currency"],
            "payer_reference": rec["customer_reference"],
            "allocations": [{"invoice_id": cid, "amount_minor": rec["amount_minor"]}],
        },
        201,
    )
    out["c_receipt_draft"] = receipt
    post("emma.whitfield", f"/customer-receipts/{receipt['id']}/submit")
    out["c_recorder_approve"] = clients["emma.whitfield"].post(
        f"{API}/customer-receipts/{receipt['id']}/approve"
    )
    out["c_receipt"] = post("richard.ashworth", f"/customer-receipts/{receipt['id']}/approve")
    out["c_invoice_after"] = ok(clients["emma.whitfield"].get(f"{API}/customer-invoices/{cid}"))
    out["c_ageing"] = ok(get("emma.whitfield", "/debtor-ageing", as_at="2026-10-31"))
    customer_id = ok(get("emma.whitfield", "/customers", search=customer))["items"][0]["id"]
    out["c_customer"] = ok(clients["emma.whitfield"].get(f"{API}/customers/{customer_id}"))

    out["ledger"] = lambda code, **params: ok(
        get("richard.ashworth", "/ledger", account_code=code, **params)
    )
    out["journal"] = lambda journal_id: ok(
        clients["richard.ashworth"].get(f"{API}/journals/{journal_id}")
    )
    return out


# =============================================================================================
# Day 4: the ledger side of scenario D, the statement import and the reconciliation, via HTTP
# =============================================================================================

D, G, H = load("D"), load("G"), load("H")
MAPPING_NAME = "Standard CSV (Transaction ID, Date, Reference, Amount)"


def user_client(ctx: dict, name: str):
    """A client signed in as `name` (created once per context)."""
    if name not in ctx["clients"]:
        ctx["clients"][name] = ctx["env"].client(name)
    return ctx["clients"][name]


def call(ctx: dict, user: str, method: str, path: str, body=None, **params):
    return user_client(ctx, user).request(method, f"{API}{path}", json=body, params=params or None)


def api(ctx: dict, user: str, method: str, path: str, body=None, status: int = 200, **params):
    return ok(call(ctx, user, method, path, body, **params), status)


def money_minor(text: str) -> int:
    return int(text.replace(",", "").replace(".", ""))


def amount_text(minor: int) -> str:
    """Minor units to a decimal string without float: -1845000 -> '-18450.00'."""
    sign = "-" if minor < 0 else ""
    return f"{sign}{abs(minor) // 100}.{abs(minor) % 100:02d}"


def opening_lines() -> list[dict]:
    """The lines of the 30 Sep 2026 opening balance journal, from H `opening_trial_balance`."""
    rows = H["inputs"]["opening_trial_balance"]["rows"]
    journals = journals_of(H)
    customer = next(
        line["dimensions"]["customer"]
        for line in journals["L1"]["lines"]
        if "customer" in line["dimensions"]
    )
    supplier_by_name = {}
    for journal_id in ("L2", "L3", "L8"):
        journal = journals[journal_id]
        code = next(
            line["dimensions"]["supplier"]
            for line in journal["lines"]
            if "supplier" in line["dimensions"]
        )
        supplier_by_name[re.search(r"Payment to (.+?) \(", journal["description"]).group(1)] = code
    lines: list[dict] = []
    for row in rows:
        side = "Dr" if row["dr_minor"] else "Cr"
        amount = row["dr_minor"] or row["cr_minor"]
        account, detail = row["account"], row["detail"]
        base = {"account_code": account, "side": side}
        if account == "1100":
            parts = [
                (ref, money_minor(money))
                for ref, money in re.findall(r"(INV-UK-\d+) £([\d,]+\.\d{2})", detail)
            ]
            assert sum(part for _, part in parts) == amount
            lines += [
                {
                    **base,
                    "amount_minor": part,
                    "counterparty_type": "customer",
                    "counterparty_code": customer,
                    "reference": ref,
                }
                for ref, part in parts
            ]
        elif account == "2100":
            parts = [
                (name.strip(), money_minor(money))
                for name, money in re.findall(r"([A-Za-z ]+?) £([\d,]+\.\d{2})", detail)
            ]
            assert sum(part for _, part in parts) == amount
            lines += [
                {
                    **base,
                    "amount_minor": part,
                    "counterparty_type": "supplier",
                    "counterparty_code": supplier_by_name[name],
                }
                for name, part in parts
            ]
        elif account == "1020":
            euros = money_minor(re.search(r"€([\d,]+\.\d{2})", detail).group(1))
            lines.append({**base, "amount_minor": euros, "currency_code": "EUR"})
        else:
            lines.append({**base, "amount_minor": amount})
    return lines


def d_lines() -> dict[str, dict]:
    return {line["id"]: line for line in D["inputs"]["ledger_lines"]}


def post_opening_balances(ctx: dict) -> None:
    """richard.ashworth prepares and submits, alison.crowther approves and posts (plan table)."""
    opening = H["inputs"]["opening_trial_balance"]
    body = {
        "company_id": ctx["company"],
        "source": "opening_balance",
        "journal_type": "standard",
        "gl_date": opening["date"],
        "description": "Opening balances (take-on)",
        "reference": f"OPENING-{opening['date']}",
        "lines": opening_lines(),
    }
    draft = api(ctx, "richard.ashworth", "POST", "/journals", body, 201)
    ctx["opening_draft"] = draft
    jid = draft["id"]
    api(ctx, "richard.ashworth", "POST", f"/journals/{jid}/submit")
    ctx["opening_queue_alison"] = api(
        ctx, "alison.crowther", "GET", "/approvals", company_id=ctx["company"]
    )
    ctx["opening_queue_richard"] = api(
        ctx, "richard.ashworth", "GET", "/approvals", company_id=ctx["company"]
    )
    ctx["opening_self_approve"] = call(ctx, "richard.ashworth", "POST", f"/journals/{jid}/approve")
    api(ctx, "alison.crowther", "POST", f"/journals/{jid}/approve")
    ctx["opening"] = api(ctx, "alison.crowther", "POST", f"/journals/{jid}/post")


def manual_journal(ctx: dict, spec: dict, d_reference: str, description: str | None = None):
    """A manual journal with the lines of a bar journal spec: james.holloway prepares and submits,
    richard.ashworth approves and posts; header reference (and counterparty line reference) is the
    D ledger reference."""
    lines = []
    for line in spec["lines"]:
        dims = line["dimensions"]
        kind = next((k for k in ("customer", "supplier") if k in dims), None)
        entry = {
            "account_code": line["account"],
            "side": line["side"],
            "amount_minor": line["txn_amount_minor"],
        }
        if kind:
            entry.update(
                counterparty_type=kind, counterparty_code=dims[kind], reference=d_reference
            )
        lines.append(entry)
    body = {
        "company_id": ctx["company"],
        "journal_type": "standard",
        "gl_date": spec["gl_date"],
        "description": description or spec["description"],
        "reference": d_reference,
        "lines": lines,
    }
    draft = api(ctx, "james.holloway", "POST", "/journals", body, 201)
    jid = draft["id"]
    api(ctx, "james.holloway", "POST", f"/journals/{jid}/submit")
    api(ctx, "richard.ashworth", "POST", f"/journals/{jid}/approve")
    return api(ctx, "richard.ashworth", "POST", f"/journals/{jid}/post")


def post_ledger_side(ctx: dict) -> None:
    """Scenario D's ledger lines, as the plan table says: opening balances (H), the A/B/C payments
    and receipt (already walked), L1 L2 L3 L8 L9 from H and the G-J2 stand-in as manual journals."""
    post_opening_balances(ctx)
    h_journals = journals_of(H)
    refs = d_lines()
    ctx["l_journals"] = {
        label: manual_journal(ctx, h_journals[label], refs[label]["reference"])
        for label in ("L1", "L2", "L3", "L8", "L9")
    }
    g_j2 = journals_of(G)["G-J2"]
    ctx["g_j2"] = manual_journal(
        ctx,
        g_j2,
        refs["L5"]["reference"],
        description="October net pay (scenario G G-J2) — manual stand-in until payroll (Day 7)",
    )


def bar_csv(mapping: dict) -> str:
    """The statement of scenario D as CSV text in the layout of `mapping` (header names)."""
    import csv
    import io

    buffer = io.StringIO()
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow(
        [
            mapping["col_bank_txn_id"],
            mapping["col_date"],
            mapping["col_reference"],
            mapping["col_amount"],
        ]
    )
    for row in D["inputs"]["statement"]["rows"]:
        writer.writerow(
            [row["bank_txn_id"], row["date"], row["reference"], amount_text(row["amount_minor"])]
        )
    return buffer.getvalue()


def statement_body(ctx: dict, **overrides) -> dict:
    inputs = D["inputs"]
    body = {
        "bank_account_id": ctx["bank_account"]["id"],
        "mapping_id": ctx["mapping"]["id"],
        "statement_reference": "MCUK-OCT-2026",
        "period_start": inputs["account"]["statement_period_start"],
        "period_end": inputs["account"]["statement_period_end"],
        "opening_balance": amount_text(inputs["opening_balances"]["bank_statement_balance_minor"]),
        "closing_balance": amount_text(inputs["statement"]["stated_closing_balance_minor"]),
        "file_name": "mcuk-gbp-2026-10.csv",
        "csv_text": bar_csv(ctx["mapping"]),
    }
    body.update(overrides)
    return body


def find_bank_account(ctx: dict) -> None:
    accounts = api(ctx, "harriet.lowe", "GET", "/bank-accounts", company_id=ctx["company"])["items"]
    code = D["inputs"]["account"]["bank_account"]
    ctx["bank_account"] = next(a for a in accounts if a["code"] == code)
    mappings = api(
        ctx, "harriet.lowe", "GET", f"/bank-accounts/{ctx['bank_account']['id']}/mappings"
    )
    ctx["mapping"] = next(m for m in mappings["items"] if m["name"] == MAPPING_NAME)


def import_bar_statement(ctx: dict) -> None:
    find_bank_account(ctx)
    ctx["preview"] = api(
        ctx, "harriet.lowe", "POST", "/bank-statements/preview", statement_body(ctx)
    )
    ctx["statement"] = api(
        ctx, "harriet.lowe", "POST", "/bank-statements", statement_body(ctx), 201
    )


def start_bar_reconciliation(ctx: dict) -> None:
    ctx["rec0"] = api(
        ctx,
        "harriet.lowe",
        "POST",
        "/reconciliations",
        {"statement_id": ctx["statement"]["id"]},
        201,
    )


def labels(rec: dict) -> dict[str, int]:
    """L1..L9 -> ledger entry id and S01..S11 -> bank transaction id of a reconciliation.

    Statement rows by row number (the YAML lists them in file order); ledger lines by GL date and
    signed amount, each of which must identify exactly one line of the bank account."""
    result: dict[str, int] = {}
    by_number = {row["row_number"]: row for row in rec["rows"]}
    for number, wanted in enumerate(D["inputs"]["statement"]["rows"], start=1):
        row = by_number[number]
        assert row["bank_txn_id"] == wanted["bank_txn_id"]
        assert row["amount_minor"] == wanted["amount_minor"]
        result[wanted["row"]] = row["id"]
    for wanted in D["inputs"]["ledger_lines"]:
        found = [
            line
            for line in rec["ledger_lines"]
            if line["gl_date"] == wanted["date"] and line["amount_minor"] == wanted["amount_minor"]
        ]
        assert len(found) == 1, f"{wanted['id']}: {len(found)} ledger lines"
        result[wanted["id"]] = found[0]["ledger_entry_id"]
    return result


def build_through_start(ctx: dict) -> dict:
    """Ledger side, bank statement imported and the reconciliation started (no decisions yet)."""
    post_ledger_side(ctx)
    import_bar_statement(ctx)
    start_bar_reconciliation(ctx)
    return ctx


def confirm_bar_proposals(ctx: dict, rec: dict) -> dict:
    """harriet.lowe confirms the two proposals of scenario D with the YAML reasons."""
    ids = labels(rec)
    for wanted in D["inputs"]["manual_matches"]["matches"]:
        (proposal,) = [
            e
            for e in rec["exceptions"]
            if e["exception_type"] == "reference_mismatch"
            and e["status"] == "open"
            and (e["bank_transaction_id"], e["ledger_entry_id"])
            == (ids[wanted["statement_row"]], ids[wanted["ledger_id"]])
        ]
        rec = api(
            ctx,
            "harriet.lowe",
            "POST",
            f"/reconciliations/{rec['id']}/exceptions/{proposal['id']}/confirm",
            {"reason": wanted["reason"]},
        )
    return rec


def post_bar_adjustments(ctx: dict, rec: dict) -> dict:
    """harriet.lowe proposes the fee and suspense journals, richard.ashworth approves both."""
    rid = rec["id"]
    for kind in ("bank_charges", "suspense"):
        rec = api(
            ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/adjustments", {"kind": kind}, 201
        )
    for adjustment in rec["adjustments"]:
        rec = api(
            ctx,
            "richard.ashworth",
            "POST",
            f"/reconciliations/{rid}/adjustments/{adjustment['id']}/approve",
        )
    return rec


def sign_off_bar_reconciliation(ctx: dict, rec: dict) -> dict:
    """harriet.lowe submits, richard.ashworth signs off."""
    rid = rec["id"]
    api(ctx, "harriet.lowe", "POST", f"/reconciliations/{rid}/submit")
    return api(ctx, "richard.ashworth", "POST", f"/reconciliations/{rid}/sign-off")


def adjust_bar_reconciliation(ctx: dict) -> dict:
    """The started reconciliation taken through proposals and adjustments (not yet submitted)."""
    rec = api(ctx, "harriet.lowe", "GET", f"/reconciliations/{ctx['rec0']['id']}")
    return post_bar_adjustments(ctx, confirm_bar_proposals(ctx, rec))


# =============================================================================================
# Day 5: the EUR 2m contract (K-J1, K-J2), BF-J1 and scenario E's revaluation, via HTTP
# =============================================================================================

E, K = load("E"), load("day5-eur-2m-contract")


def k_journals() -> dict[str, dict]:
    return journals_of(K)


def dimension(spec: dict, key: str) -> str | None:
    """The first value of a dimension (customer, supplier, project, invoice) on a bar journal."""
    for line in spec["lines"]:
        if key in line["dimensions"]:
            return line["dimensions"][key]
    return None


def register_bar_contract(ctx: dict) -> dict:
    """hannah.doyle (Project Accountant) registers the contract from the YAML: its milestones, the
    customer and the project by code. The signing rate is looked up server-side, never sent."""
    inputs, company = K["inputs"], ctx["company"]
    customers = api(ctx, "emma.whitfield", "GET", "/customers", company_id=company)["items"]
    customer = next(c for c in customers if c["code"] == inputs["customer"]["code"])
    projects = api(ctx, "hannah.doyle", "GET", "/projects", company_id=company)
    project = next(p for p in projects if p["code"] == inputs["project"]["code"])
    currency = k_journals()["K-J1"]["lines"][0]["txn_currency"]
    ctx["contract_body"] = {
        "company_id": company,
        "contract_number": inputs["project"]["contract"],
        "customer_id": customer["id"],
        "project_id": project["id"],
        "title": inputs["project"]["name"],
        "currency_code": currency,
        "contract_value_minor": inputs["project"]["contract_value_eur_minor"],
        "signed_on": inputs["project"]["signed_date"],
        "milestones": [
            {
                "code": m["id"],
                "description": f"Milestone {m['id']}",
                "share_percent": f"{Decimal(m['share_pct']):.2f}",
                "amount_minor": m["eur_minor"],
            }
            for m in inputs["milestones"]
        ],
    }
    ctx["customer"], ctx["project"] = customer, project
    ctx["contract"] = api(ctx, "hannah.doyle", "POST", "/contracts", ctx["contract_body"], 201)
    return ctx["contract"]


def post_k_j1(ctx: dict) -> dict:
    """K-J1: emma.whitfield prepares and submits INV-UK-1201, james.holloway approves."""
    inputs, spec = K["inputs"], k_journals()["K-J1"]
    invoice = api(
        ctx,
        "emma.whitfield",
        "POST",
        "/customer-invoices",
        {
            "company_id": ctx["company"],
            "customer_code": inputs["customer"]["code"],
            "invoice_date": spec["gl_date"],
            "project_code": inputs["project"]["code"],
            "contract_reference": inputs["project"]["contract"],
            "description": spec["description"],
            "retention_rate": "0",
            "number": inputs["m1_invoice"]["id"],
            "lines": [
                {
                    "description": spec["description"],
                    "project_code": inputs["project"]["code"],
                    "amount_minor": spec["lines"][0]["txn_amount_minor"],
                }
            ],
        },
        201,
    )
    ctx["k_invoice_draft"] = invoice
    api(ctx, "emma.whitfield", "POST", f"/customer-invoices/{invoice['id']}/submit")
    ctx["k_invoice"] = api(
        ctx, "james.holloway", "POST", f"/customer-invoices/{invoice['id']}/approve"
    )
    return ctx["k_invoice"]


def link_bar_milestone(ctx: dict) -> dict:
    """hannah.doyle links milestone M1 to INV-UK-1201."""
    m1_code = K["inputs"]["m1_invoice"]["id"]
    milestone = ctx["contract"]["milestones"][0]
    ctx["contract_linked"] = api(
        ctx,
        "hannah.doyle",
        "POST",
        f"/contracts/{ctx['contract']['id']}/milestones/{milestone['id']}/link-invoice",
        {"customer_invoice_id": ctx["k_invoice"]["id"]},
    )
    assert m1_code == ctx["k_invoice"]["invoice_number"]
    return ctx["contract_linked"]


def post_k_j2(ctx: dict) -> dict:
    """K-J2: emma.whitfield records the EUR receipt into BA-UK-EUR-01 (chosen from
    `/settlement-bank-accounts`), richard.ashworth approves."""
    receipt = K["inputs"]["receipt"]
    accounts = api(
        ctx,
        "emma.whitfield",
        "GET",
        "/settlement-bank-accounts",
        company_id=ctx["company"],
        kind="ar_receipt",
        currency="EUR",
    )["items"]
    ctx["k_bank_choices"] = accounts
    bank = next(a for a in accounts if a["code"] == receipt["bank_account"])
    draft = api(
        ctx,
        "emma.whitfield",
        "POST",
        "/customer-receipts",
        {
            "company_id": ctx["company"],
            "customer_code": K["inputs"]["customer"]["code"],
            "receipt_date": receipt["date"],
            "amount_minor": receipt["eur_minor"],
            "currency_code": k_journals()["K-J2"]["lines"][0]["txn_currency"],
            "bank_account_id": bank["id"],
            "payer_reference": "NOORDZEE M1",
            "allocations": [
                {"invoice_id": ctx["k_invoice"]["id"], "amount_minor": receipt["eur_minor"]}
            ],
        },
        201,
    )
    ctx["k_receipt_draft"] = draft
    api(ctx, "emma.whitfield", "POST", f"/customer-receipts/{draft['id']}/submit")
    ctx["k_receipt"] = api(
        ctx, "richard.ashworth", "POST", f"/customer-receipts/{draft['id']}/approve"
    )
    return ctx["k_receipt"]


def post_bf_j1(ctx: dict) -> dict:
    """BF-J1 (scenario H): sophie.hartley prepares the Bayern invoice (no PO), james.holloway
    approves, with the Day 3 AP actors."""
    spec = journals_of(H)["BF-J1"]
    expense = spec["lines"][0]
    invoice = api(
        ctx,
        "sophie.hartley",
        "POST",
        "/supplier-invoices",
        {
            "company_id": ctx["company"],
            "counterparty_code": dimension(spec, "supplier"),
            "supplier_invoice_number": dimension(spec, "invoice"),
            "invoice_date": spec["gl_date"],
            "lines": [
                {
                    "description": spec["description"],
                    "account_code": expense["account"],
                    "project_code": dimension(spec, "project"),
                    "amount_minor": expense["txn_amount_minor"],
                }
            ],
        },
        201,
    )
    api(ctx, "sophie.hartley", "POST", f"/supplier-invoices/{invoice['id']}/submit")
    ctx["bf_invoice"] = api(
        ctx, "james.holloway", "POST", f"/supplier-invoices/{invoice['id']}/approve"
    )
    return ctx["bf_invoice"]


def walk_day5(ctx: dict) -> dict:
    """Everything E's ledger needs, through the API, on top of the Day 3/4 walk (`walk_abc` and
    `post_ledger_side`): the contract, K-J1, the M1 link, K-J2 and BF-J1."""
    register_bar_contract(ctx)
    post_k_j1(ctx)
    link_bar_milestone(ctx)
    post_k_j2(ctx)
    post_bf_j1(ctx)
    return ctx


def bar_period(ctx: dict, on: str) -> dict:
    """The MCUK financial period that contains the date `on`."""
    periods = api(ctx, "harriet.lowe", "GET", "/financial-periods", company_id=ctx["company"])
    return next(p for p in periods if p["start_date"] <= on <= p["end_date"])


def prepare_bar_revaluation(ctx: dict) -> dict:
    """harriet.lowe (Group Treasury Analyst) previews, then prepares, the October revaluation."""
    period = bar_period(ctx, E["inputs"]["revaluation_date"])
    body = {"company_id": ctx["company"], "period_id": period["id"]}
    ctx["e_period"] = period
    ctx["e_preview"] = api(ctx, "harriet.lowe", "POST", "/fx-revaluations/preview", body)
    ctx["e_revaluation"] = api(ctx, "harriet.lowe", "POST", "/fx-revaluations", body, 201)
    return ctx["e_revaluation"]


def approve_bar_revaluation(ctx: dict) -> dict:
    """richard.ashworth (Financial Controller) approves and so posts it."""
    ctx["e_posted"] = api(
        ctx,
        "richard.ashworth",
        "POST",
        f"/fx-revaluations/{ctx['e_revaluation']['id']}/approve",
    )
    return ctx["e_posted"]


# =============================================================================================
# Day 6: project finance (scenario F) and retention release 1 (scenario C, C-J3), via HTTP
# =============================================================================================

F = load("F")
DEMO_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "day6_demo.yaml"
DEMO6 = yaml.safe_load(DEMO_FIXTURE.read_text(encoding="utf-8"))
# Demo variation of BTH (NOT a bar figure): prepared by rachel.stanton and left pending, so it
# must not change any F figure.
DEMO_VARIATION = {
    "description": "Additional retaining wall to the east ramp (client instruction, pending)",
    "revenue_change_minor": 12000000,
    "cost_change_minor": 9000000,
    "effective_on": "2026-10-28",
}


def f_costs() -> dict[str, int]:
    """F `actual_cost_breakdown` keyed by category (the `_minor` suffix dropped)."""
    return {k.removesuffix("_minor"): v for k, v in F["inputs"]["actual_cost_breakdown"].items()}


def journal_count(env) -> int:
    from sqlalchemy import func, select

    from app.models import JournalHeader

    with env.session() as db:
        return db.scalar(select(func.count()).select_from(JournalHeader))


def _party(ctx: dict, kind: str, code: str) -> dict:
    items = api(ctx, "emma.whitfield", "GET", f"/{kind}", company_id=ctx["company"], search=code)
    return next(c for c in items["items"] if c["code"] == code)


def _project(ctx: dict, code: str) -> dict:
    projects = api(ctx, "hannah.doyle", "GET", "/projects", company_id=ctx["company"])
    return next(p for p in projects if p["code"] == code)


def register_bth_contract(ctx: dict) -> dict:
    """hannah.doyle registers CT-UK-2024-011 (applications basis, no retention) from F and the
    demo fixture."""
    inputs, demo = F["inputs"], DEMO6["bth"]["contract"]
    customer = _party(ctx, "customers", inputs["project"]["customer_code"])
    project = _project(ctx, inputs["project"]["code"])
    ctx["bth_project"] = project
    ctx["bth_contract_body"] = {
        "company_id": ctx["company"],
        "contract_number": demo["contract_number"],
        "customer_id": customer["id"],
        "project_id": project["id"],
        "title": inputs["project"]["name"],
        "currency_code": F["functional_currency"],
        "contract_value_minor": inputs["contract_value_minor"],
        "signed_on": demo["signed_on"],
        "billing_basis": demo["billing_basis"],
        "retention_rate": demo["retention_rate"],
        "milestones": [],
    }
    ctx["bth_contract"] = api(
        ctx, "hannah.doyle", "POST", "/contracts", ctx["bth_contract_body"], 201
    )
    return ctx["bth_contract"]


def take_on_bth(ctx: dict) -> dict:
    """hannah.doyle prepares the BTH take-on (F actual cost breakdown, billed to date), the
    approver of the fixture approves it."""
    demo, users = DEMO6["bth"], DEMO6["bth"]["demo_users"]
    pid = ctx["bth_project"]["id"]
    ctx["bth_take_on_draft"] = api(
        ctx,
        users["preparer"],
        "POST",
        f"/projects/{pid}/take-on",
        {
            "take_on_date": demo["take_on"]["take_on_date"],
            "reference": demo["take_on"]["reference"],
            "notes": demo["take_on"]["notes"],
            "costs": [{"category": c, "amount_minor": a} for c, a in f_costs().items()],
            "billed_minor": F["inputs"]["billed_to_date_minor"],
        },
        201,
    )
    ctx["bth_take_on"] = api(
        ctx,
        users["take_on_approver"],
        "POST",
        f"/project-take-ons/{ctx['bth_take_on_draft']['id']}/approve",
    )
    return ctx["bth_take_on"]


def budget_bth(ctx: dict) -> dict:
    users = DEMO6["bth"]["demo_users"]
    pid = ctx["bth_project"]["id"]
    ctx["bth_budget_draft"] = api(
        ctx,
        users["preparer"],
        "POST",
        f"/projects/{pid}/budgets",
        {
            "lines": [
                {"category": c, "amount_minor": a} for c, a in DEMO6["bth"]["budget_lines"].items()
            ],
            "notes": "Original budget",
        },
        201,
    )
    ctx["bth_budget"] = api(
        ctx,
        users["budget_approver"],
        "POST",
        f"/project-budgets/{ctx['bth_budget_draft']['id']}/approve",
    )
    return ctx["bth_budget"]


def pos_bth(ctx: dict) -> list[dict]:
    """The two BTH purchase orders of the fixture: the raiser submits, the approver approves."""
    users = DEMO6["bth"]["demo_users"]
    orders = []
    for spec in DEMO6["bth"]["purchase_orders"]:
        po = api(
            ctx,
            users["po_raiser"],
            "POST",
            "/purchase-orders",
            {
                "company_id": ctx["company"],
                "supplier_code": spec["supplier_code"],
                "order_date": spec["order_date"],
                "lines": [
                    {
                        "description": spec["description"],
                        "account_code": spec["account_code"],
                        "project_code": DEMO6["bth"]["project_code"],
                        "quantity_centi": 100,
                        "unit": "lot",
                        "unit_price_minor": spec["amount_minor"],
                    }
                ],
            },
            201,
        )
        api(ctx, users["po_raiser"], "POST", f"/purchase-orders/{po['id']}/submit")
        orders.append(
            api(ctx, users["po_approver"], "POST", f"/purchase-orders/{po['id']}/approve")
        )
    ctx["bth_pos"] = orders
    return orders


def forecast_bth(ctx: dict) -> dict:
    """The forecast dated `inputs.reporting_date` (hannah prepares, james.holloway approves)."""
    demo, users = DEMO6["bth"]["forecast"], DEMO6["bth"]["demo_users"]
    assert demo["forecast_date"] == F["inputs"]["reporting_date"]
    pid = ctx["bth_project"]["id"]
    ctx["bth_forecast_draft"] = api(
        ctx,
        users["preparer"],
        "POST",
        f"/projects/{pid}/forecasts",
        {
            "forecast_date": demo["forecast_date"],
            "commentary": demo["commentary"],
            "lines": [{"category": c, "uncommitted_minor": a} for c, a in demo["lines"].items()],
        },
        201,
    )
    ctx["bth_forecast"] = api(
        ctx,
        users["forecast_approver"],
        "POST",
        f"/project-forecasts/{ctx['bth_forecast_draft']['id']}/approve",
    )
    return ctx["bth_forecast"]


def variation_bth(ctx: dict) -> dict:
    """rachel.stanton (Project Manager) prepares a variation that stays pending."""
    pid = ctx["bth_project"]["id"]
    preparer = DEMO6["bth"]["demo_users"]["variation_preparer"]
    ctx["bth_variation"] = api(
        ctx, preparer, "POST", f"/projects/{pid}/variations", DEMO_VARIATION, 201
    )
    return ctx["bth_variation"]


def wip_bth(ctx: dict) -> dict:
    """The October valuation: hannah.doyle prepares, richard.ashworth approves."""
    users = DEMO6["bth"]["demo_users"]
    pid = ctx["bth_project"]["id"]
    period = bar_period(ctx, F["inputs"]["reporting_date"])
    ctx["bth_wip_period"] = period
    ctx["bth_wip_draft"] = api(
        ctx, users["preparer"], "POST", f"/projects/{pid}/wip", {"period_id": period["id"]}, 201
    )
    ctx["bth_wip"] = api(
        ctx,
        users["wip_approver"],
        "POST",
        f"/work-in-progress/{ctx['bth_wip_draft']['id']}/approve",
    )
    return ctx["bth_wip"]


def register_tiu_contract(ctx: dict) -> dict:
    """hannah.doyle registers CT-UK-2025-004 with the fixture's retention terms."""
    demo = DEMO6["tiu"]["contract"]
    customer = _party(ctx, "customers", C["inputs"]["customer"]["code"])
    project = _project(ctx, C["inputs"]["project"]["code"])
    ctx["tiu_project"] = project
    ctx["tiu_contract_body"] = {
        "company_id": ctx["company"],
        "contract_number": demo["contract_number"],
        "customer_id": customer["id"],
        "project_id": project["id"],
        "title": C["inputs"]["project"]["name"],
        "currency_code": C["functional_currency"],
        "contract_value_minor": demo["contract_value_minor"],
        "signed_on": demo["signed_on"],
        "billing_basis": demo["billing_basis"],
        "retention_rate": demo["retention_rate"],
        "retention_release_1_share": demo["retention_release_1_share"],
        "defects_period_months": demo["defects_period_months"],
        "expected_completion_on": demo["expected_completion_on"],
        "milestones": [],
    }
    assert demo["contract_number"] == C["inputs"]["project"]["contract"]
    ctx["tiu_contract"] = api(
        ctx, "hannah.doyle", "POST", "/contracts", ctx["tiu_contract_body"], 201
    )
    return ctx["tiu_contract"]


RELEASE_TYPES = {
    "retention_release_1": "practical_completion",
    "retention_release_2": "making_good_defects",
}


def prepare_release(ctx: dict, key: str) -> dict:
    """emma.whitfield (AR officer) prepares the release of `retention_release_1|2` of C: the
    certificate, its date and the release invoice number come from the YAML."""
    spec = C["inputs"][key]
    ctx[f"{key}_draft"] = api(
        ctx,
        "emma.whitfield",
        "POST",
        f"/contracts/{ctx['tiu_contract']['id']}/retention-releases",
        {
            "certificate_type": RELEASE_TYPES[key],
            "certificate_number": spec["certificate"],
            "certificate_date": spec["certificate_date"],
            "release_invoice_number": spec["release_invoice"],
        },
        201,
    )
    return ctx[f"{key}_draft"]


def approve_release(ctx: dict, key: str) -> dict:
    """james.holloway approves (and so posts) the release: C-J3 / C-J5."""
    ctx[key] = api(
        ctx,
        "james.holloway",
        "POST",
        f"/retention-releases/{ctx[f'{key}_draft']['id']}/approve",
    )
    return ctx[key]


def receive_release(ctx: dict, key: str) -> dict:
    """emma.whitfield records the receipt of the release invoice (Day 3 flow, unchanged) on the
    YAML `received_date`, richard.ashworth approves it: C-J4 / C-J6."""
    spec = C["inputs"][key]
    release = ctx[key]
    amount = release["release_minor"]
    draft = api(
        ctx,
        "emma.whitfield",
        "POST",
        "/customer-receipts",
        {
            "company_id": ctx["company"],
            "customer_code": C["inputs"]["customer"]["code"],
            "receipt_date": spec["received_date"],
            "amount_minor": amount,
            "currency_code": C["functional_currency"],
            "payer_reference": f"THAMESIDE RELEASE {spec['certificate']}",
            "allocations": [
                {"invoice_id": release["customer_invoice"]["id"], "amount_minor": amount}
            ],
        },
        201,
    )
    api(ctx, "emma.whitfield", "POST", f"/customer-receipts/{draft['id']}/submit")
    ctx[f"{key}_receipt"] = api(
        ctx, "richard.ashworth", "POST", f"/customer-receipts/{draft['id']}/approve"
    )
    return ctx[f"{key}_receipt"]


def walk_f(ctx: dict) -> dict:
    """Scenario F's state: the BTH contract, original budget, take-on, two POs, forecast, a pending
    variation and the October WIP valuation. Posts no journal."""
    ctx["journals_before_f"] = journal_count(ctx["env"])
    register_bth_contract(ctx)
    budget_bth(ctx)
    take_on_bth(ctx)
    pos_bth(ctx)
    forecast_bth(ctx)
    variation_bth(ctx)
    wip_bth(ctx)
    ctx["journals_after_f"] = journal_count(ctx["env"])
    return ctx


def walk_c_release_1(ctx: dict) -> dict:
    """The TIU contract and release 1 (C-J3): the only Day 6 journal."""
    register_tiu_contract(ctx)
    prepare_release(ctx, "retention_release_1")
    approve_release(ctx, "retention_release_1")
    ctx["journals_after_c_j3"] = journal_count(ctx["env"])
    return ctx


def walk_day6(ctx: dict) -> dict:
    """Everything Day 6 asserts through the API, on top of the Day 2-5 walks (the shared journey):
    scenario F's state (no journal) then retention release 1 (C-J3, dated 20 Nov 2026)."""
    walk_f(ctx)
    walk_c_release_1(ctx)
    return ctx


# =============================================================================================
# Day 7: payroll (scenario G, on top of Day 4's L5 stand-in) and the timesheet cost flow
# (scenario B), via HTTP
# =============================================================================================

DEMO7_FIXTURE = Path(__file__).resolve().parent / "fixtures" / "day7_demo.yaml"
DEMO7 = yaml.safe_load(DEMO7_FIXTURE.read_text(encoding="utf-8"))
PAYROLL_PREPARER = DEMO7["actors"]["preparer"]
PAYROLL_APPROVER = DEMO7["actors"]["approver"]
G_INPUTS = G["inputs"]
G_RUN = G_INPUTS["run"]


def g_net_pay() -> int:
    return G["expected"]["totals"]["net_pay_minor"]


def net_pay_journals(ctx: dict) -> list[dict]:
    """Posted MCUK journals that carry the G run's net pay: Dr 2230 / Cr bank, exactly two lines,
    the amount of the run's net pay, referencing the run (the stand-in L5, or a net pay journal the
    run posted itself)."""
    summaries = api(ctx, PAYROLL_APPROVER, "GET", "/journals", company_id=ctx["company"])
    found = []
    for summary in summaries:
        if summary["status"] != "posted":
            continue
        reference = summary.get("reference") or ""
        source_reference = summary.get("source_reference") or ""
        if G_RUN["id"] not in (reference, source_reference.split("/")[0]):
            continue
        detail = api(ctx, PAYROLL_APPROVER, "GET", f"/journals/{summary['id']}")
        lines = detail["lines"]
        if (
            len(lines) == 2
            and lines[0]["account"]["code"] == "2230"
            and lines[0]["side"] == "Dr"
            and lines[0]["functional_amount_minor"] == g_net_pay()
        ):
            found.append(detail)
    return found


def g_bank_account(ctx: dict) -> dict:
    accounts = api(ctx, "harriet.lowe", "GET", "/bank-accounts", company_id=ctx["company"])["items"]
    return next(a for a in accounts if a["gl_account"]["code"] == G_RUN["net_pay_paid_from"])


def g_run_body(ctx: dict, **overrides) -> dict:
    body = {
        "company_id": ctx["company"],
        "pay_group": DEMO7["pay_group"],
        "pay_period_start": G_RUN["pay_period_start"],
        "pay_period_end": G_RUN["pay_period_end"],
        "pay_date": G_RUN["pay_date"],
        "gl_date": G_RUN["gl_date"],
        "bank_account_id": g_bank_account(ctx)["id"],
        "run_number": G_RUN["id"],
    }
    body.update(overrides)
    return body


def g_overtime_inputs() -> dict:
    """Overtime hours of the three scenario G employees, in centi-hours, from the YAML."""
    return {
        "items": [
            {"employee_number": e["id"], "overtime_hours_centi": centi(e["overtime_hours"])}
            for e in G_INPUTS["employees"]
        ]
    }


def prepare_g_run(ctx: dict) -> dict:
    """lauren.nicholls creates PAYROLL-UK-2026-10, enters the overtime hours, calculates and
    submits; the run is left pending approval."""
    ctx["g_run_draft"] = api(ctx, PAYROLL_PREPARER, "POST", "/payroll-runs", g_run_body(ctx), 201)
    run_id = ctx["g_run_draft"]["id"]
    ctx["g_run_inputs"] = api(
        ctx, PAYROLL_PREPARER, "PUT", f"/payroll-runs/{run_id}/inputs", g_overtime_inputs()
    )
    ctx["g_run_calculated"] = api(
        ctx, PAYROLL_PREPARER, "POST", f"/payroll-runs/{run_id}/calculate"
    )
    ctx["g_run_pending"] = api(ctx, PAYROLL_PREPARER, "POST", f"/payroll-runs/{run_id}/submit")
    return ctx["g_run_pending"]


def walk_g(ctx: dict) -> dict:
    """Scenario G through the API on the shared journey: the run is prepared by lauren.nicholls,
    richard.ashworth approves (G-J1 is the only journal posted), paying is refused because Day 4's
    L5 already carries the net pay, and richard.ashworth adopts L5 (no posting)."""
    ctx["g_journals_before"] = journal_count(ctx["env"])
    ctx["g_net_pay_journals_before"] = net_pay_journals(ctx)
    assert len(ctx["g_net_pay_journals_before"]) == 1, "Day 4's L5 stand-in must be the only one"
    ctx["g_j2"] = ctx["g_net_pay_journals_before"][0]
    prepare_g_run(ctx)
    run_id = ctx["g_run_draft"]["id"]
    ctx["g_preparer_approve"] = call(
        ctx, PAYROLL_PREPARER, "POST", f"/payroll-runs/{run_id}/approve"
    )
    ctx["g_run_approved"] = api(ctx, PAYROLL_APPROVER, "POST", f"/payroll-runs/{run_id}/approve")
    ctx["g_journals_after_approve"] = journal_count(ctx["env"])
    ctx["g_pay_refused"] = call(ctx, PAYROLL_APPROVER, "POST", f"/payroll-runs/{run_id}/pay")
    ctx["g_journals_after_pay_refused"] = journal_count(ctx["env"])
    ctx["g_candidates"] = api(
        ctx, PAYROLL_APPROVER, "GET", f"/payroll-runs/{run_id}/net-pay-candidates"
    )
    ctx["g_run_paid"] = api(
        ctx,
        PAYROLL_APPROVER,
        "POST",
        f"/payroll-runs/{run_id}/adopt-net-pay",
        {"journal_id": ctx["g_j2"]["id"]},
    )
    ctx["g_journals_after"] = journal_count(ctx["env"])
    ctx["g_net_pay_journals_after"] = net_pay_journals(ctx)
    ctx["g_j1"] = api(
        ctx, PAYROLL_APPROVER, "GET", f"/journals/{ctx['g_run_paid']['journal']['id']}"
    )
    ctx["g_l5_after"] = api(ctx, PAYROLL_APPROVER, "GET", f"/journals/{ctx['g_j2']['id']}")
    ctx["g_liabilities"] = api(
        ctx,
        PAYROLL_APPROVER,
        "GET",
        "/payroll-liabilities",
        company_id=ctx["company"],
        as_at=G_RUN["pay_period_end"],
    )
    ctx["g_loans"] = api(
        ctx,
        PAYROLL_APPROVER,
        "GET",
        "/employee-loans",
        company_id=ctx["company"],
        as_at=G_RUN["pay_period_end"],
    )
    return ctx


def walk_b_cost_flow(ctx: dict) -> dict:
    """hannah.doyle reads the cost-flow view of the scenario B timesheet (read-only)."""
    number = B["inputs"]["timesheet"]["id"]
    found = api(
        ctx, "hannah.doyle", "GET", "/timesheets", company_id=ctx["company"], search=number
    )["items"]
    ctx["b_timesheet_id"] = next(t for t in found if t["timesheet_number"] == number)["id"]
    ctx["b_journals_before_read"] = journal_count(ctx["env"])
    ctx["b_cost_flow"] = api(
        ctx, "hannah.doyle", "GET", f"/timesheets/{ctx['b_timesheet_id']}/cost-flow"
    )
    ctx["b_journals_after_read"] = journal_count(ctx["env"])
    return ctx


def walk_day7(ctx: dict) -> dict:
    """Everything Day 7 asserts through the API on the shared journey (after Day 4's L5 stand-in
    and Day 6's walk): the payroll run G (G-J1 posted, L5 adopted as G-J2) and the B cost flow.
    Non-bar demos (expenses, requisitions) are NOT part of this walk."""
    walk_g(ctx)
    walk_b_cost_flow(ctx)
    return ctx
