from odoo import _, fields, models
from odoo.exceptions import UserError


class SaccoSavingsTransaction(models.Model):
    _name = "sacco.savings.transaction"
    _inherit = ["sacco.savings.transaction", "sacco.accounting.bridge"]
    _description = "SACCO Savings Transaction"

    bank_reference = fields.Char(
        string="Bank Reference",
        copy=False,
        index=True,
        help="External statement or bank transaction reference used to prevent duplicate imports.",
    )
    statement_import_line_id = fields.Many2one(
        "sacco.statement.import.line",
        string="Statement Import Row",
        readonly=True,
        copy=False,
        ondelete="set null",
    )

    _sql_constraints = [
        (
            "sacco_savings_transaction_bank_reference_unique",
            "unique(bank_reference)",
            "The bank reference must be unique.",
        ),
    ]

    def _execute_transaction(self):
        for transaction in self:
            if transaction.move_id or transaction.type != "deposit":
                super(SaccoSavingsTransaction, transaction)._execute_transaction()
                continue

            company = transaction.company_id
            if not company.savings_liability_account_id:
                raise UserError(
                    _(
                        "Configure the Savings Liability Account on %(company)s before approving savings deposits."
                    )
                    % {"company": company.display_name}
                )

            label = _("%(member)s Savings Deposit") % {
                "member": transaction.member_id.display_name,
            }
            move = transaction._create_sacco_journal_entry(
                transaction._get_sacco_cash_account(),
                company.savings_liability_account_id,
                transaction.amount,
                label,
            )
            transaction.move_id = move.id
