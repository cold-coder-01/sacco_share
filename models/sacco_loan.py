from calendar import monthrange

from odoo import _, fields, models
from odoo.exceptions import UserError


class SaccoLoan(models.Model):
    _name = "sacco.loan"
    _inherit = ["sacco.loan", "sacco.accounting.bridge"]
    _description = "SACCO Loan"

    move_id = fields.Many2one(
        "account.move",
        string="Journal Entry",
        readonly=True,
        copy=False,
    )
    last_interest_accrual_date = fields.Date(
        string="Last Loan Interest Accrual",
        readonly=True,
        copy=False,
    )
    last_interest_accrual_move_id = fields.Many2one(
        "account.move",
        string="Last Interest Accrual Entry",
        readonly=True,
        copy=False,
    )

    def action_disburse(self):
        result = super().action_disburse()
        for loan in self.filtered(lambda record: not record.move_id):
            company = loan.company_id
            if not company.loan_asset_account_id:
                raise UserError(
                    _("Configure the Loan Asset Account on %(company)s before loan disbursement.")
                    % {"company": company.display_name}
                )
            label = _("%(member)s Loan Disbursement") % {
                "member": loan.member_id.display_name,
            }
            move = loan._create_sacco_journal_entry(
                company.loan_asset_account_id,
                loan._get_sacco_cash_account(),
                loan.requested_amount,
                label,
            )
            loan.move_id = move.id
        return result

    def _get_monthly_interest_accrual_amount(self, period_start, period_end):
        self.ensure_one()
        return sum(
            self.repayment_line_ids.filtered(
                lambda line: line.state != "canceled" and period_start <= line.date <= period_end
            ).mapped("interest")
        )

    def _create_interest_accrual_move(self, period_start, period_end, amount):
        self.ensure_one()
        company = self.company_id
        if not company.sacco_journal_id:
            raise UserError(
                _("Configure the SACCO Journal on %(company)s before accruing loan interest.")
                % {"company": company.display_name}
            )
        if not company.loan_interest_receivable_account_id:
            raise UserError(
                _("Configure the Loan Interest Receivable account on %(company)s before accruing loan interest.")
                % {"company": company.display_name}
            )
        if not company.loan_interest_income_account_id:
            raise UserError(
                _("Configure the Loan Interest Income account on %(company)s before accruing loan interest.")
                % {"company": company.display_name}
            )

        analytic_distribution = False
        if company.branch_analytic_account_id:
            analytic_distribution = {str(company.branch_analytic_account_id.id): 100.0}

        reference = _("%(member)s loan interest accrual %(period)s") % {
            "member": self.member_id.display_name,
            "period": period_end.strftime("%Y-%m"),
        }
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": period_end,
                "journal_id": company.sacco_journal_id.id,
                "company_id": company.id,
                "partner_id": self.member_id.id,
                "ref": reference,
                "line_ids": [
                    fields.Command.create(
                        {
                            "name": reference,
                            "partner_id": self.member_id.id,
                            "account_id": company.loan_interest_receivable_account_id.id,
                            "debit": amount,
                            "credit": 0.0,
                            "analytic_distribution": analytic_distribution,
                        }
                    ),
                    fields.Command.create(
                        {
                            "name": reference,
                            "partner_id": self.member_id.id,
                            "account_id": company.loan_interest_income_account_id.id,
                            "debit": 0.0,
                            "credit": amount,
                            "analytic_distribution": analytic_distribution,
                        }
                    ),
                ],
            }
        )
        move.action_post()
        self.write(
            {
                "last_interest_accrual_date": period_end,
                "last_interest_accrual_move_id": move.id,
            }
        )
        return move

    @classmethod
    def _is_last_day_of_month(cls, date_value):
        return date_value.day == monthrange(date_value.year, date_value.month)[1]

    def _cron_accrue_monthly_loan_interest(self):
        today = fields.Date.context_today(self)
        if not self._is_last_day_of_month(today):
            return True

        period_start = today.replace(day=1)
        period_end = today
        loans = self.search(
            [
                ("state", "=", "disbursed"),
                ("company_id", "!=", False),
            ]
        )
        for loan in loans:
            if loan.last_interest_accrual_date == period_end:
                continue
            amount = round(loan._get_monthly_interest_accrual_amount(period_start, period_end), 2)
            if amount <= 0:
                continue
            loan._create_interest_accrual_move(period_start, period_end, amount)
        return True
