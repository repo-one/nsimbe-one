"""Bank statement CSV parsing, R0 duplicate detection, preview and import (Day 4, piece P1).

`parse_statement_csv` is pure (text and a column mapping in, rows and per-row errors out) and uses
Decimal from text only, never float. `preview_bank_statement` saves nothing. `import_bank_statement`
stores every row, duplicates included (status `duplicate`, `duplicate_of_id` set), and refuses a
file with row errors, a statement whose non-duplicate rows do not take the opening balance to the
stated closing balance, the same file twice (409 `statement_already_imported`) and an overlapping
period (409 `statement_period_overlap`).

CSV conventions: a UTF-8 byte order mark is ignored; blank lines are skipped; `row_number` counts
the data rows (header and blank lines excluded) from 1, `line_number` is the physical line of the
file. Amounts are signed (+ money in, - money out) or debit / credit columns (both positive;
credit = money in). Amount text: optional sign, digits with optional correct thousands commas,
at most 2 decimals. R0 compares bank transaction IDs exactly (after trimming).
"""

import csv
import hashlib
import io
import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.engines.banking.accounts import (
    MAX_MINOR,
    as_date,
    as_minor_text,
    audit,
    clean_text,
    decimal_text_to_minor,
    err,
    load,
    validate_bank_account,
)
from app.engines.ledger.money import format_minor
from app.models import BankStatement, BankTransaction, StatementImportMapping

MAX_CSV_BYTES = 1_000_000
MAX_ROWS = 5000
MAX_TXN_ID_LENGTH = 30
MAX_REFERENCE_LENGTH = 200
_DATE_PATTERNS = {
    "YYYY-MM-DD": re.compile(r"^(\d{4})-(\d{2})-(\d{2})\Z"),
    "DD/MM/YYYY": re.compile(r"^(\d{2})/(\d{2})/(\d{4})\Z"),
}
_FIELDS = ("bank_txn_id", "date", "reference", "amount", "debit", "credit")


@dataclass
class RowError:
    row_number: int
    line_number: int
    field: str
    code: str
    message: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "row_number": self.row_number,
            "line_number": self.line_number,
            "field": self.field,
            "code": self.code,
            "message": self.message,
        }


@dataclass
class ParsedRow:
    row_number: int
    line_number: int
    bank_txn_id: str | None = None
    txn_date: date | None = None
    reference: str = ""
    amount_minor: int | None = None
    errors: list[RowError] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


@dataclass
class ParsedStatement:
    rows: list[ParsedRow]  # every data row, with its errors

    @property
    def errors(self) -> list[RowError]:
        return [error for row in self.rows for error in row.errors]


@dataclass(frozen=True)
class Duplicate:
    """Row `row_number` repeats an earlier transaction: in this file (`of_row_number`) or already
    stored (`of_transaction_id`, the id of the earlier non-duplicate bank transaction)."""

    row_number: int
    of_row_number: int | None
    of_transaction_id: int | None


# --- parsing -------------------------------------------------------------------------------


def _resolve_columns(mapping: Any, header: list[str] | None) -> dict[str, int]:
    """Zero-based position of every mapped field. Header names win; digits are 1-based indexes."""
    wanted = {
        "bank_txn_id": mapping.col_bank_txn_id,
        "date": mapping.col_date,
        "reference": mapping.col_reference,
        "amount": mapping.col_amount,
        "debit": mapping.col_debit,
        "credit": mapping.col_credit,
    }
    names = [cell.strip().lower() for cell in header] if header is not None else []
    positions: dict[str, int] = {}
    for key, column in wanted.items():
        if column is None:
            continue
        text = str(column).strip()
        if header is not None and text.lower() in names:
            positions[key] = names.index(text.lower())
        elif text.isascii() and text.isdigit() and int(text) >= 1:
            positions[key] = int(text) - 1
        else:
            raise err(
                "missing_column",
                f"The mapped column {text!r} ({key}) is not in the file header "
                f"({', '.join(cell.strip() for cell in header or [])}).",
            )
    return positions


def _parse_date(text: str, date_format: str) -> date | None:
    match = _DATE_PATTERNS[date_format].match(text.strip())
    if match is None:
        return None
    first, second, third = (int(part) for part in match.groups())
    year, month, day = (
        (first, second, third) if date_format == "YYYY-MM-DD" else (third, second, first)
    )
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _signed_amount(cells: dict[str, str], mapping: Any, row: ParsedRow) -> int | None:
    """Minor units of the row or None (with the error recorded on the row)."""

    def fail(field_name: str, code: str, message: str) -> None:
        row.errors.append(RowError(row.row_number, row.line_number, field_name, code, message))

    if mapping.col_amount is not None:
        text = cells.get("amount", "").strip()
        if not text:
            fail("amount", "amount_missing", "The amount is empty.")
            return None
        minor = decimal_text_to_minor(text)
        if minor is None:
            fail(
                "amount",
                "invalid_amount",
                f"Amount {text!r} is not a decimal number with at most 2 decimal places.",
            )
            return None
    else:
        parts: dict[str, int] = {}
        for key in ("debit", "credit"):
            text = cells.get(key, "").strip()
            if not text:
                continue
            value = decimal_text_to_minor(text)
            if value is None:
                fail(
                    key,
                    "invalid_amount",
                    f"{key.capitalize()} {text!r} is not a decimal number with at most 2 places.",
                )
                return None
            if value < 0 or text.startswith("-"):
                fail(key, "invalid_amount", f"{key.capitalize()} must be positive, not {text!r}.")
                return None
            if value:
                parts[key] = value
        if len(parts) == 2:
            fail("debit", "debit_and_credit", "A row cannot have both a debit and a credit.")
            return None
        if not parts:
            fail("debit", "amount_missing", "The row has neither a debit nor a credit amount.")
            return None
        minor = parts["credit"] if "credit" in parts else -parts["debit"]
    if minor == 0:
        fail("amount", "zero_amount", "A statement row cannot have a zero amount.")
        return None
    if abs(minor) > MAX_MINOR:
        fail("amount", "amount_too_large", "The amount is too large.")
        return None
    return minor


def parse_statement_csv(
    csv_text: str,
    mapping: Any,
    *,
    period_start: date | None = None,
    period_end: date | None = None,
) -> ParsedStatement:
    """Parse statement CSV text with a column mapping (a `StatementImportMapping` or anything with
    its fields). Row problems become `RowError`s on the rows; file problems (too big, not CSV,
    missing header column, too many rows, no rows) raise `DocumentError`."""
    if not isinstance(csv_text, str):
        raise err("invalid_file", "The statement file must be text.")
    if len(csv_text.encode("utf-8")) > MAX_CSV_BYTES:
        raise err(
            "file_too_large", f"The statement file is larger than {MAX_CSV_BYTES} bytes.", 413
        )
    text = csv_text[1:] if csv_text.startswith("﻿") else csv_text
    try:
        reader = csv.reader(io.StringIO(text, newline=""), delimiter=mapping.delimiter)
        records = [(reader.line_num, record) for record in reader]
    except csv.Error as error:
        raise err("invalid_csv", f"The file is not valid CSV: {error}.") from error
    # csv.reader reports line_num after reading the record; keep it as the record's last line.
    records = [(line, record) for line, record in records if any(cell.strip() for cell in record)]
    header: list[str] | None = None
    if mapping.has_header:
        if not records:
            raise err("empty_file", "The statement file is empty; a header row was expected.")
        header = records.pop(0)[1]
    positions = _resolve_columns(mapping, header)
    if not records:
        raise err("no_rows", "The statement file has no data rows.")
    if len(records) > MAX_ROWS:
        raise err("too_many_rows", f"The statement has more than {MAX_ROWS} rows.")

    rows: list[ParsedRow] = []
    for number, (line, record) in enumerate(records, start=1):
        row = ParsedRow(row_number=number, line_number=line)
        cells: dict[str, str] = {}
        for key, position in positions.items():
            if position >= len(record):
                row.errors.append(
                    RowError(
                        number, line, key, "missing_cell", f"The row has no column {position + 1}."
                    )
                )
            else:
                cells[key] = record[position]

        def add(field_name: str, code: str, message: str, *, _row=row) -> None:
            _row.errors.append(
                RowError(_row.row_number, _row.line_number, field_name, code, message)
            )

        if "bank_txn_id" in cells:
            txn_id = cells["bank_txn_id"].strip()
            if not txn_id:
                add("bank_txn_id", "missing_transaction_id", "The bank transaction ID is empty.")
            elif len(txn_id) > MAX_TXN_ID_LENGTH:
                add(
                    "bank_txn_id",
                    "transaction_id_too_long",
                    f"The bank transaction ID is longer than {MAX_TXN_ID_LENGTH} characters.",
                )
            else:
                row.bank_txn_id = txn_id
        if "date" in cells:
            parsed = _parse_date(cells["date"], mapping.date_format)
            if parsed is None:
                add(
                    "date",
                    "invalid_date",
                    f"Date {cells['date'].strip()!r} is not a valid {mapping.date_format} date.",
                )
            elif (period_start and parsed < period_start) or (period_end and parsed > period_end):
                add(
                    "date",
                    "date_outside_period",
                    f"Date {parsed.isoformat()} is outside the statement period.",
                )
                row.txn_date = parsed
            else:
                row.txn_date = parsed
        if "reference" in cells:
            reference = " ".join(cells["reference"].split())
            if len(reference) > MAX_REFERENCE_LENGTH:
                add(
                    "reference",
                    "reference_too_long",
                    f"The reference is longer than {MAX_REFERENCE_LENGTH} characters.",
                )
            row.reference = reference
        if not any(
            error.code == "missing_cell" and error.field in ("amount", "debit", "credit")
            for error in row.errors
        ):
            row.amount_minor = _signed_amount(cells, mapping, row)
        rows.append(row)
    return ParsedStatement(rows=rows)


# --- R0 duplicates -------------------------------------------------------------------------


def identify_duplicates(
    session: Session, bank_account_id: int, rows: list[ParsedRow]
) -> dict[int, Duplicate]:
    """R0: row number -> `Duplicate` for every row whose bank transaction ID repeats an earlier row
    of the file (rows in row order) or an earlier non-duplicate transaction of the same bank
    account. A repeat always points at the first occurrence."""
    stored = {
        txn_id: row_id
        for row_id, txn_id in session.execute(
            select(BankTransaction.id, BankTransaction.bank_txn_id).where(
                BankTransaction.bank_account_id == bank_account_id,
                BankTransaction.status != "duplicate",
            )
        )
    }
    first_in_file: dict[str, int] = {}
    duplicates: dict[int, Duplicate] = {}
    for row in sorted(rows, key=lambda r: r.row_number):
        if row.bank_txn_id is None:
            continue
        if row.bank_txn_id in stored:
            duplicates[row.row_number] = Duplicate(row.row_number, None, stored[row.bank_txn_id])
        elif row.bank_txn_id in first_in_file:
            duplicates[row.row_number] = Duplicate(
                row.row_number, first_in_file[row.bank_txn_id], None
            )
        else:
            first_in_file[row.bank_txn_id] = row.row_number
    return duplicates


# --- preview and import --------------------------------------------------------------------


@dataclass
class StatementInput:
    bank_account_id: int
    mapping: StatementImportMapping
    statement_reference: str
    period_start: date
    period_end: date
    opening_balance_minor: int
    closing_balance_minor: int
    file_name: str
    csv_text: str


@dataclass
class StatementPreview:
    """What an import would do; nothing is saved. `blocking` lists why it would be refused."""

    bank_account_code: str
    currency_code: str
    rows: list[ParsedRow]
    errors: list[RowError]
    duplicates: dict[int, Duplicate]
    balance: dict[str, Any]
    file_sha256: str
    blocking: list[dict[str, str]]

    @property
    def can_import(self) -> bool:
        return not self.blocking


def _read_input(session: Session, data: Mapping[str, Any]) -> StatementInput:
    account = validate_bank_account(session, data.get("bank_account_id"))
    mapping = load(session, StatementImportMapping, data.get("mapping_id"), "Mapping")
    if mapping.bank_account_id != account.id:
        raise err("mapping_wrong_account", "The mapping belongs to another bank account.")
    start = as_date(data.get("period_start"), "Period start")
    end = as_date(data.get("period_end"), "Period end")
    if end < start:
        raise err("invalid_period", "The period end cannot be before the period start.")
    file_name = clean_text(data.get("file_name"), "File name", 255)
    csv_text = data.get("csv_text")
    if not isinstance(csv_text, str):
        raise err("invalid_file", "csv_text is required (the file read as text).")
    return StatementInput(
        bank_account_id=account.id,
        mapping=mapping,
        statement_reference=clean_text(data.get("statement_reference"), "Statement reference", 50),  # type: ignore[arg-type]
        period_start=start,
        period_end=end,
        opening_balance_minor=as_minor_text(data.get("opening_balance"), "Opening balance"),
        closing_balance_minor=as_minor_text(data.get("closing_balance"), "Closing balance"),
        file_name=file_name,  # type: ignore[arg-type]
        csv_text=csv_text,
    )


def _balance(
    inp: StatementInput, rows: list[ParsedRow], duplicates: dict[int, Duplicate], currency: str
) -> dict[str, Any]:
    counted = [r for r in rows if r.ok and r.row_number not in duplicates]
    total = sum(r.amount_minor or 0 for r in counted)
    computed = inp.opening_balance_minor + total
    difference = inp.closing_balance_minor - computed
    agrees = difference == 0 and all(r.ok for r in rows)
    sentence = (
        f"Opening {currency} {format_minor(inp.opening_balance_minor)} + {len(counted)} rows "
        f"({format_minor(total)}) = {currency} {format_minor(computed)}, "
        + (
            "agrees to the stated closing balance."
            if difference == 0
            else f"does not agree to the stated closing balance {currency} "
            f"{format_minor(inp.closing_balance_minor)} (difference {format_minor(difference)})."
        )
    )
    return {
        "opening_balance_minor": inp.opening_balance_minor,
        "closing_balance_minor": inp.closing_balance_minor,
        "rows_counted": len(counted),
        "rows_total_minor": total,
        "computed_closing_minor": computed,
        "difference_minor": difference,
        "agrees": agrees,
        "message": sentence,
    }


def _problems(
    session: Session, inp: StatementInput, sha: str, errors: list[RowError], balance: dict
) -> list[dict[str, str]]:
    blocking: list[dict[str, str]] = []
    if (
        session.scalars(
            select(BankStatement.id).where(
                BankStatement.bank_account_id == inp.bank_account_id,
                BankStatement.file_sha256 == sha,
            )
        ).first()
        is not None
    ):
        blocking.append(
            {
                "code": "statement_already_imported",
                "message": "This file has already been imported for this bank account.",
            }
        )
    overlap = session.scalars(
        select(BankStatement).where(
            BankStatement.bank_account_id == inp.bank_account_id,
            BankStatement.period_start <= inp.period_end,
            BankStatement.period_end >= inp.period_start,
        )
    ).first()
    if overlap is not None:
        blocking.append(
            {
                "code": "statement_period_overlap",
                "message": f"The period overlaps statement {overlap.statement_reference} "
                f"({overlap.period_start} to {overlap.period_end}).",
            }
        )
    if errors:
        blocking.append(
            {
                "code": "statement_has_errors",
                "message": f"{len(errors)} row error(s) must be fixed before import.",
            }
        )
    elif not balance["agrees"]:
        blocking.append({"code": "statement_unbalanced", "message": balance["message"]})
    return blocking


def _analyse(session: Session, data: Mapping[str, Any]):
    inp = _read_input(session, data)
    account = validate_bank_account(session, inp.bank_account_id)
    parsed = parse_statement_csv(
        inp.csv_text, inp.mapping, period_start=inp.period_start, period_end=inp.period_end
    )
    duplicates = identify_duplicates(session, account.id, parsed.rows)
    balance = _balance(inp, parsed.rows, duplicates, account.currency_code)
    sha = hashlib.sha256(inp.csv_text.encode("utf-8")).hexdigest()
    return inp, account, parsed, duplicates, balance, sha


def preview_bank_statement(
    session: Session, user_id: int, data: Mapping[str, Any]
) -> StatementPreview:
    """Parse and check a statement exactly as an import would, saving nothing (no audit row)."""
    inp, account, parsed, duplicates, balance, sha = _analyse(session, data)
    return StatementPreview(
        bank_account_code=account.code,
        currency_code=account.currency_code,
        rows=parsed.rows,
        errors=parsed.errors,
        duplicates=duplicates,
        balance=balance,
        file_sha256=sha,
        blocking=_problems(session, inp, sha, parsed.errors, balance),
    )


def import_bank_statement(session: Session, user_id: int, data: Mapping[str, Any]) -> BankStatement:
    """Store the statement and all its rows (duplicates included, status `duplicate`)."""
    inp, account, parsed, duplicates, balance, sha = _analyse(session, data)
    blocking = _problems(session, inp, sha, parsed.errors, balance)
    if blocking:
        first = blocking[0]
        status = (
            409
            if first["code"] in ("statement_already_imported", "statement_period_overlap")
            else 422
        )
        raise err(
            first["code"],
            first["message"],
            status,
            blocking=blocking,
            errors=[error.as_dict() for error in parsed.errors],
            balance=balance,
        )
    statement = BankStatement(
        company_id=account.company_id,
        bank_account_id=account.id,
        mapping_id=inp.mapping.id,
        statement_reference=inp.statement_reference,
        period_start=inp.period_start,
        period_end=inp.period_end,
        opening_balance_minor=inp.opening_balance_minor,
        closing_balance_minor=inp.closing_balance_minor,
        file_name=inp.file_name,
        file_sha256=sha,
        rows_imported=len(parsed.rows),
        duplicates_excluded=len(duplicates),
        imported_by_user_id=user_id,
    )
    session.add(statement)
    session.flush()
    stored: dict[int, int] = {}  # row number -> bank_transactions.id
    for row in parsed.rows:
        duplicate = duplicates.get(row.row_number)
        original = None
        if duplicate is not None:
            original = (
                duplicate.of_transaction_id
                if duplicate.of_transaction_id is not None
                else stored[duplicate.of_row_number]
            )
        txn = BankTransaction(
            company_id=account.company_id,
            bank_account_id=account.id,
            statement_id=statement.id,
            row_number=row.row_number,
            bank_txn_id=row.bank_txn_id,
            txn_date=row.txn_date,
            reference=row.reference,
            amount_minor=row.amount_minor,
            currency_code=account.currency_code,
            status="duplicate" if duplicate is not None else "unmatched",
            duplicate_of_id=original,
        )
        session.add(txn)
        session.flush()
        stored[row.row_number] = txn.id
    audit(
        session,
        user_id,
        account.company_id,
        "bank_statement",
        statement.id,
        "imported",
        bank_account=account.code,
        statement_reference=statement.statement_reference,
        rows=len(parsed.rows),
        duplicates=len(duplicates),
        file_sha256=sha,
        closing_balance_minor=statement.closing_balance_minor,
    )
    return statement
