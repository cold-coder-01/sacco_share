import base64
import csv
import io
import json
import re
from datetime import datetime

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError

try:
    from openpyxl import load_workbook
except ImportError:
    load_workbook = None


class SaccoStatementImport(models.Model):
    _name = "sacco.statement.import"
    _description = "SACCO Statement Import"
    _order = "date_imported desc, id desc"

    import_file = fields.Binary(string="Statement File", required=True)
    import_filename = fields.Char(string="Filename")
    statement_type = fields.Selection(
        [
            ("telebirr", "Telebirr"),
            ("cbe", "CBE"),
            ("generic", "Generic"),
        ],
        required=True,
        default="generic",
    )
    company_id = fields.Many2one(
        "res.company",
        string="Branch",
        required=True,
        default=lambda self: self.env.company.id,
    )
    date_imported = fields.Datetime(readonly=True, copy=False)
    line_ids = fields.One2many("sacco.statement.import.line", "import_id", string="Imported Rows")
    matched_line_count = fields.Integer(compute="_compute_line_counts", store=True)
    unmatched_line_count = fields.Integer(compute="_compute_line_counts", store=True)
    duplicate_line_count = fields.Integer(compute="_compute_line_counts", store=True)
    generated_transaction_count = fields.Integer(compute="_compute_line_counts", store=True)

    @api.depends("line_ids.match_status", "line_ids.transaction_id")
    def _compute_line_counts(self):
        for record in self:
            lines = record.line_ids
            record.matched_line_count = len(lines.filtered(lambda line: line.match_status == "matched"))
            record.unmatched_line_count = len(lines.filtered(lambda line: line.match_status == "unmatched"))
            record.duplicate_line_count = len(lines.filtered(lambda line: line.match_status == "duplicate"))
            record.generated_transaction_count = len(lines.filtered("transaction_id"))

    def _normalize_header(self, value):
        return re.sub(r"[^a-z0-9]+", "", (value or "").strip().lower())

    def _find_column(self, normalized_map, *aliases):
        for alias in aliases:
            key = self._normalize_header(alias)
            if key in normalized_map:
                return normalized_map[key]
        return False

    def _extract_rows(self):
        self.ensure_one()
        if not self.import_file:
            raise UserError(_("Upload a statement file before processing."))

        raw = base64.b64decode(self.import_file)
        filename = (self.import_filename or "").lower()

        if filename.endswith(".xlsx") or (not filename.endswith(".csv") and raw[:2] == b"PK"):
            return self._extract_xlsx_rows(raw)
        return self._extract_csv_rows(raw)

    def _extract_csv_rows(self, raw):
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError:
            text = raw.decode("latin-1")
        reader = csv.DictReader(io.StringIO(text))
        return [dict(row) for row in reader]

    def _extract_xlsx_rows(self, raw):
        if not load_workbook:
            raise UserError(_("Excel import requires the Python package openpyxl on the Odoo server."))

        workbook = load_workbook(filename=io.BytesIO(raw), read_only=True, data_only=True)
        sheet = workbook.active
        rows = list(sheet.iter_rows(values_only=True))
        if not rows:
            return []

        headers = [str(cell or "").strip() for cell in rows[0]]
        data_rows = []
        for values in rows[1:]:
            row = {}
            for index, header in enumerate(headers):
                row[header] = values[index] if index < len(values) else ""
            data_rows.append(row)
        return data_rows

    def _get_amount_from_row(self, row, normalized_map):
        amount_key = self._find_column(
            normalized_map,
            "amount",
            "credit",
            "deposit amount",
            "paid in",
            "trans amount",
            "transaction amount",
            "value",
        )
        debit_key = self._find_column(normalized_map, "debit", "withdrawal", "paid out")
        credit_key = self._find_column(normalized_map, "credit", "deposit", "paid in")

        if credit_key and row.get(credit_key) not in (None, ""):
            credit = self._parse_amount(row.get(credit_key))
            if credit > 0:
                return credit

        if amount_key and row.get(amount_key) not in (None, ""):
            return self._parse_amount(row.get(amount_key))

        if debit_key and row.get(debit_key) not in (None, ""):
            debit = self._parse_amount(row.get(debit_key))
            if debit:
                return -abs(debit)
        return 0.0

    def _parse_amount(self, value):
        if value in (None, ""):
            return 0.0
        if isinstance(value, (int, float)):
            return float(value)
        text = str(value).strip()
        negative = text.startswith("(") and text.endswith(")")
        cleaned = re.sub(r"[^0-9.\-]", "", text)
        if not cleaned:
            return 0.0
        amount = float(cleaned)
        return -abs(amount) if negative else amount

    def _parse_date(self, value):
        if not value:
            return fields.Date.context_today(self)
        if isinstance(value, datetime):
            return value.date()
        text = str(value).strip()
        for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%Y/%m/%d"):
            try:
                return datetime.strptime(text, fmt).date()
            except ValueError:
                continue
        return fields.Date.context_today(self)

    def _extract_identifiers(self, description):
        phone_match = re.search(r"(?<!\d)(\d{10})(?!\d)", description or "")
        member_match = re.search(r"\b(MEM-[A-Z0-9]{4,})\b", (description or "").upper())
        return (
            phone_match.group(1) if phone_match else False,
            member_match.group(1) if member_match else False,
        )

    def _search_member(self, phone_number=False, member_code=False):
        Partner = self.env["res.partner"].sudo()

        if member_code:
            for field_name in ("ref", "member_no", "member_number", "member_code", "membership_no"):
                if field_name in Partner._fields:
                    partner = Partner.search([(field_name, "=", member_code)], limit=1)
                    if partner:
                        return partner

        if phone_number:
            phone_variants = {
                phone_number,
                f"0{phone_number[-9:]}" if len(phone_number) == 10 else phone_number,
                f"+251{phone_number[-9:]}" if len(phone_number) >= 9 else phone_number,
            }
            for field_name in ("mobile", "phone"):
                if field_name not in Partner._fields:
                    continue
                for value in phone_variants:
                    partner = Partner.search([(field_name, "ilike", value)], limit=1)
                    if partner:
                        return partner
        return Partner.browse()

    def _get_statement_journal(self):
        self.ensure_one()
        if not self.company_id.sacco_journal_id:
            raise UserError(
                _("Configure the SACCO Journal on %(company)s before importing statements.")
                % {"company": self.company_id.display_name}
            )
        return self.company_id.sacco_journal_id

    def _get_statement_liquidity_account(self):
        journal = self._get_statement_journal()
        if not journal.default_account_id:
            raise UserError(
                _("Configure a default account on the SACCO Journal %(journal)s before importing statements.")
                % {"journal": journal.display_name}
            )
        return journal.default_account_id

    def _get_member_savings_account(self, member):
        account = self.env["sacco.savings.account"].search(
            [
                ("member_id", "=", member.id),
                ("company_id", "=", self.company_id.id),
                ("state", "=", "open"),
                ("account_type", "in", ["compulsory", "voluntary", "fixed"]),
            ],
            order="account_type",
            limit=1,
        )
        if not account:
            raise UserError(
                _("No open savings account was found for %(member)s in %(company)s.")
                % {"member": member.display_name, "company": self.company_id.display_name}
            )
        return account

    def _prepare_statement_move_vals(self, line, debit_account, credit_account, partner=False, reference_suffix=False):
        journal = self._get_statement_journal()
        analytic_distribution = False
        if self.company_id.branch_analytic_account_id:
            analytic_distribution = {str(self.company_id.branch_analytic_account_id.id): 100.0}
        reference = line.bank_reference or line.description
        if reference_suffix:
            reference = "%s - %s" % (reference, reference_suffix)
        return {
            "move_type": "entry",
            "date": line.statement_date,
            "journal_id": journal.id,
            "company_id": self.company_id.id,
            "partner_id": partner.id if partner else False,
            "ref": reference,
            "line_ids": [
                fields.Command.create(
                    {
                        "name": line.description,
                        "partner_id": partner.id if partner else False,
                        "account_id": debit_account.id,
                        "debit": line.amount,
                        "credit": 0.0,
                        "analytic_distribution": analytic_distribution,
                    }
                ),
                fields.Command.create(
                    {
                        "name": line.description,
                        "partner_id": partner.id if partner else False,
                        "account_id": credit_account.id,
                        "debit": 0.0,
                        "credit": line.amount,
                        "analytic_distribution": analytic_distribution,
                    }
                ),
            ],
        }

    def _post_statement_move(self, line, debit_account, credit_account, partner=False, reference_suffix=False):
        move = self.env["account.move"].create(
            self._prepare_statement_move_vals(line, debit_account, credit_account, partner, reference_suffix)
        )
        move.action_post()
        return move

    def _prepare_transaction_vals(self, line, member, savings_account, posted_move):
        return {
            "savings_account_id": savings_account.id,
            "transaction_date": line.statement_date,
            "amount": abs(line.amount),
            "type": "deposit",
            "journal_id": self._get_statement_journal().id,
            "liquidity_account_id": self._get_statement_liquidity_account().id,
            "move_id": posted_move.id,
            "bank_reference": line.bank_reference or False,
            "statement_import_line_id": line.id,
            "state": "draft",
        }

    def _create_statement_transaction(self, line, member, posted_move):
        if line.transaction_id:
            return line.transaction_id
        if line.bank_reference and self.env["sacco.savings.transaction"].search_count(
            [("bank_reference", "=", line.bank_reference)]
        ):
            line.write(
                {
                    "match_status": "duplicate",
                    "notes": _("Skipped because bank reference %(reference)s already exists.")
                    % {"reference": line.bank_reference},
                }
            )
            return self.env["sacco.savings.transaction"]

        savings_account = self._get_member_savings_account(member)
        transaction = self.env["sacco.savings.transaction"].create(
            self._prepare_transaction_vals(line, member, savings_account, posted_move)
        )
        line.write(
            {
                "member_id": member.id,
                "match_status": "matched",
                "transaction_id": transaction.id,
                "notes": False,
            }
        )
        return transaction

    def _process_matched_line(self, line, member):
        savings_account = self._get_member_savings_account(member)
        move = self._post_statement_move(
            line,
            self._get_statement_liquidity_account(),
            savings_account._get_liability_account(),
            partner=member,
            reference_suffix=_("Matched Statement Deposit"),
        )
        self._create_statement_transaction(line, member, move)
        return move

    def _process_unmatched_line(self, line):
        if not self.company_id.suspense_clearing_account_id:
            raise UserError(
                _("Configure a Suspense Clearing Account on %(company)s before processing unmatched statement rows.")
                % {"company": self.company_id.display_name}
            )
        move = self._post_statement_move(
            line,
            self._get_statement_liquidity_account(),
            self.company_id.suspense_clearing_account_id,
            reference_suffix=_("Suspense Receipt"),
        )
        line.write(
            {
                "suspense_move_id": move.id,
                "notes": _("Receipt posted to suspense pending member identification."),
            }
        )
        return move

    def _reclass_suspense_for_line(self, line, member):
        savings_account = self._get_member_savings_account(member)
        move = self._post_statement_move(
            line,
            self.company_id.suspense_clearing_account_id,
            savings_account._get_liability_account(),
            partner=member,
            reference_suffix=_("Suspense Reclass"),
        )
        line.write({"reclass_move_id": move.id})
        return move

    def _ensure_reprocessable(self):
        for record in self:
            if record.line_ids.filtered(lambda line: line.transaction_id or line.suspense_move_id or line.reclass_move_id):
                raise ValidationError(
                    _("This import already created accounting entries or transactions. Create a new batch instead of reprocessing it.")
                )

    def action_process_statement(self):
        self._ensure_reprocessable()
        for record in self:
            rows = record._extract_rows()
            record.line_ids.unlink()

            line_commands = []
            for sequence, row in enumerate(rows, start=1):
                normalized_map = {
                    record._normalize_header(key): key for key in row.keys() if key is not None and str(key).strip()
                }
                description_key = record._find_column(
                    normalized_map,
                    "description",
                    "details",
                    "narration",
                    "remark",
                    "remarks",
                    "transaction detail",
                )
                reference_key = record._find_column(
                    normalized_map,
                    "transaction reference",
                    "transaction ref",
                    "reference",
                    "txn id",
                    "telebirr txn id",
                    "receipt no",
                    "receipt number",
                )
                date_key = record._find_column(
                    normalized_map,
                    "date",
                    "transaction date",
                    "posting date",
                    "value date",
                )

                description = str(row.get(description_key) or _("Statement Row %s") % sequence).strip()
                bank_reference = str(row.get(reference_key) or "").strip() or False
                amount = record._get_amount_from_row(row, normalized_map)
                statement_date = record._parse_date(row.get(date_key))
                phone_number, member_code = record._extract_identifiers(description)
                member = record._search_member(phone_number=phone_number, member_code=member_code)

                status = "unmatched"
                notes = False
                if amount <= 0:
                    notes = _("Only positive deposit amounts are imported into savings transactions.")
                elif bank_reference and self.env["sacco.savings.transaction"].search_count(
                    [("bank_reference", "=", bank_reference)]
                ):
                    status = "duplicate"
                    notes = _("This bank reference already exists on a savings transaction.")
                elif member:
                    status = "matched"
                else:
                    notes = _("No member matched the extracted phone/member pattern.")

                line_commands.append(
                    fields.Command.create(
                        {
                            "sequence": sequence,
                            "statement_date": statement_date,
                            "description": description,
                            "bank_reference": bank_reference,
                            "amount": amount,
                            "raw_identifier": member_code or phone_number or False,
                            "member_id": member.id if member else False,
                            "match_status": status,
                            "raw_payload": json.dumps(row, default=str),
                            "notes": notes,
                        }
                    )
                )

            record.write(
                {
                    "date_imported": fields.Datetime.now(),
                    "line_ids": line_commands,
                }
            )

            for line in record.line_ids.filtered(lambda item: item.amount > 0 and item.match_status != "duplicate"):
                if line.match_status == "matched" and line.member_id:
                    record._process_matched_line(line, line.member_id)
                elif line.match_status == "unmatched":
                    record._process_unmatched_line(line)
        return True

    def action_view_unmatched_rows(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Unmatched Statement Rows"),
            "res_model": "sacco.statement.import.line",
            "view_mode": "list,form",
            "domain": [("import_id", "=", self.id), ("match_status", "=", "unmatched")],
            "context": {"default_import_id": self.id},
            "target": "current",
        }


class SaccoStatementImportLine(models.Model):
    _name = "sacco.statement.import.line"
    _description = "SACCO Statement Import Line"
    _order = "sequence, id"

    import_id = fields.Many2one("sacco.statement.import", required=True, ondelete="cascade")
    sequence = fields.Integer(default=10)
    company_id = fields.Many2one(related="import_id.company_id", store=True, readonly=True)
    statement_date = fields.Date(string="Statement Date")
    description = fields.Char(required=True)
    bank_reference = fields.Char(string="Transaction Reference")
    amount = fields.Float(required=True)
    raw_identifier = fields.Char(string="Extracted Identifier")
    member_id = fields.Many2one("res.partner", string="Matched Member")
    manual_member_id = fields.Many2one("res.partner", string="Manual Member")
    match_status = fields.Selection(
        [
            ("matched", "Matched"),
            ("unmatched", "Unmatched"),
            ("duplicate", "Duplicate"),
        ],
        required=True,
        default="unmatched",
    )
    transaction_id = fields.Many2one("sacco.savings.transaction", readonly=True, copy=False)
    suspense_move_id = fields.Many2one("account.move", readonly=True, copy=False)
    reclass_move_id = fields.Many2one("account.move", readonly=True, copy=False)
    raw_payload = fields.Text(string="Raw Row Payload", readonly=True)
    notes = fields.Text()

    def action_create_transaction(self):
        for line in self:
            member = line.manual_member_id or line.member_id
            if not member:
                raise UserError(_("Select a member before generating a savings transaction."))
            if line.amount <= 0:
                raise ValidationError(_("Only positive deposit rows can generate savings transactions."))
            if line.bank_reference and line.import_id.env["sacco.savings.transaction"].search_count(
                [("bank_reference", "=", line.bank_reference)]
            ):
                line.write(
                    {
                        "match_status": "duplicate",
                        "notes": _("Skipped because bank reference %(reference)s already exists.")
                        % {"reference": line.bank_reference},
                    }
                )
                continue
            if line.suspense_move_id and not line.reclass_move_id:
                posted_move = line.import_id._reclass_suspense_for_line(line, member)
            elif line.reclass_move_id:
                posted_move = line.reclass_move_id
            else:
                posted_move = line.import_id._process_matched_line(line, member)
                continue
            line.import_id._create_statement_transaction(line, member, posted_move)
        return True

    def action_retry_match(self):
        for line in self:
            phone_number, member_code = line.import_id._extract_identifiers(line.description)
            member = line.import_id._search_member(phone_number=phone_number, member_code=member_code)
            line.write(
                {
                    "member_id": member.id if member else False,
                    "raw_identifier": member_code or phone_number or False,
                    "match_status": "matched" if member else "unmatched",
                    "notes": False if member else _("No member matched the extracted phone/member pattern."),
                }
            )
        return True
