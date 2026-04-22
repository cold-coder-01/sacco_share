from odoo import _, fields, models
from odoo.exceptions import UserError


class SaccoAccountingBridge(models.AbstractModel):
    _name = "sacco.accounting.bridge"
    _description = "SACCO Accounting Bridge"

    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Branch Analytic Account",
        domain="[('company_id', 'in', (False, company_id))]",
        help="Analytic tag applied to SACCO journal lines for branch-level reporting.",
    )

    def _get_sacco_company(self):
        self.ensure_one()
        if "company_id" in self._fields and self.company_id:
            return self.company_id
        return self.env.company

    def _get_sacco_partner(self):
        self.ensure_one()
        if "partner_id" in self._fields:
            return self.partner_id
        if "member_id" in self._fields:
            return self.member_id
        return self.env["res.partner"]

    def _get_sacco_transaction_date(self):
        self.ensure_one()
        for field_name in ("transaction_date", "purchase_date", "disbursement_date", "date"):
            if field_name in self._fields and self[field_name]:
                return self[field_name]
        return fields.Date.context_today(self)

    def _get_sacco_move_field_name(self):
        return "move_id"

    def _get_sacco_move(self):
        self.ensure_one()
        field_name = self._get_sacco_move_field_name()
        if field_name not in self._fields:
            return self.env["account.move"]
        return self[field_name]

    def _get_sacco_journal(self):
        company = self._get_sacco_company()
        if not company.sacco_journal_id:
            raise UserError(
                _("Configure the SACCO Journal on %(company)s before posting SACCO transactions.")
                % {"company": company.display_name}
            )
        return company.sacco_journal_id

    def _get_sacco_cash_account(self):
        journal = self._get_sacco_journal()
        if not journal.default_account_id:
            raise UserError(
                _("Configure a default account on the SACCO Journal %(journal)s before posting.")
                % {"journal": journal.display_name}
            )
        return journal.default_account_id

    def _get_sacco_analytic_account(self):
        self.ensure_one()
        if "analytic_account_id" in self._fields and self.analytic_account_id:
            return self.analytic_account_id
        return self._get_sacco_company().branch_analytic_account_id

    def _prepare_sacco_analytic_distribution(self, analytic_account):
        if not analytic_account:
            return False
        return {str(analytic_account.id): 100.0}

    def _prepare_sacco_line_vals(
        self,
        label,
        account,
        debit,
        credit,
        partner,
        currency,
        amount_currency,
        analytic_account=False,
    ):
        values = {
            "name": label,
            "account_id": account.id,
            "partner_id": partner.id if partner else False,
            "debit": debit,
            "credit": credit,
        }
        if currency:
            values["currency_id"] = currency.id
            values["amount_currency"] = amount_currency
        analytic_distribution = self._prepare_sacco_analytic_distribution(analytic_account)
        if analytic_distribution:
            values["analytic_distribution"] = analytic_distribution
        return values

    def _create_sacco_journal_entry(self, debit_acc, credit_acc, amount, label):
        self.ensure_one()
        if self._get_sacco_move():
            return self._get_sacco_move()
        if amount <= 0:
            raise UserError(_("Journal entry amount must be greater than zero."))

        company = self._get_sacco_company()
        journal = self._get_sacco_journal()
        partner = self._get_sacco_partner()
        analytic_account = self._get_sacco_analytic_account()
        date = self._get_sacco_transaction_date()
        company_currency = company.currency_id
        transaction_currency = (
            self.currency_id if "currency_id" in self._fields and self.currency_id else company_currency
        )
        balance_amount = transaction_currency._convert(amount, company_currency, company, date)
        foreign_currency = transaction_currency if transaction_currency != company_currency else False

        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": date,
                "journal_id": journal.id,
                "company_id": company.id,
                "partner_id": partner.id if partner else False,
                "ref": label,
                "line_ids": [
                    fields.Command.create(
                        self._prepare_sacco_line_vals(
                            label,
                            debit_acc,
                            balance_amount,
                            0.0,
                            partner,
                            foreign_currency,
                            amount if foreign_currency else 0.0,
                            analytic_account,
                        )
                    ),
                    fields.Command.create(
                        self._prepare_sacco_line_vals(
                            label,
                            credit_acc,
                            0.0,
                            balance_amount,
                            partner,
                            foreign_currency,
                            -amount if foreign_currency else 0.0,
                            analytic_account,
                        )
                    ),
                ],
            }
        )
        move.action_post()
        return move

    def action_view_journal_entry(self):
        self.ensure_one()
        move = self._get_sacco_move()
        if not move:
            raise UserError(_("No journal entry has been created yet for this transaction."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Journal Entry"),
            "res_model": "account.move",
            "res_id": move.id,
            "view_mode": "form",
            "target": "current",
        }
