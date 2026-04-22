from odoo import api, fields, models


class SaccoLoanDashboard(models.Model):
    _inherit = "sacco.loan"

    disbursement_date = fields.Date(
        string="Disbursement Date",
        readonly=True,
        copy=False,
    )
    days_in_arrears = fields.Integer(
        string="Days in Arrears",
        compute="_compute_portfolio_risk_fields",
        readonly=True,
    )
    outstanding_principal = fields.Monetary(
        string="Outstanding Principal",
        currency_field="currency_id",
        compute="_compute_portfolio_risk_fields",
        readonly=True,
    )
    par30_principal_amount = fields.Monetary(
        string="PAR 30 Principal",
        currency_field="currency_id",
        compute="_compute_portfolio_risk_fields",
        readonly=True,
    )
    par90_principal_amount = fields.Monetary(
        string="PAR 90 Principal",
        currency_field="currency_id",
        compute="_compute_portfolio_risk_fields",
        readonly=True,
    )

    @api.depends("repayment_line_ids.state", "repayment_line_ids.date", "repayment_line_ids.principal")
    def _compute_portfolio_risk_fields(self):
        today = fields.Date.context_today(self)
        for loan in self:
            unpaid_lines = loan.repayment_line_ids.filtered(lambda line: line.state in ("pending", "overdue"))
            overdue_lines = unpaid_lines.filtered(lambda line: line.date and line.date < today)
            overdue_days = [(today - line.date).days for line in overdue_lines]
            outstanding_principal = sum(unpaid_lines.mapped("principal"))
            loan.days_in_arrears = max(overdue_days) if overdue_days else 0
            loan.outstanding_principal = outstanding_principal
            loan.par30_principal_amount = outstanding_principal if loan.days_in_arrears > 30 else 0.0
            loan.par90_principal_amount = outstanding_principal if loan.days_in_arrears > 90 else 0.0

    def action_disburse(self):
        result = super().action_disburse()
        today = fields.Date.context_today(self)
        self.filtered(lambda loan: not loan.disbursement_date and loan.state == "disbursed").write(
            {"disbursement_date": today}
        )
        return result


class SaccoLoanRepaymentLineDashboard(models.Model):
    _inherit = "sacco.loan.repayment.line"

    paid_date = fields.Date(
        string="Paid Date",
        readonly=True,
        copy=False,
    )
    paid_amount = fields.Monetary(
        string="Paid Amount",
        currency_field="currency_id",
        compute="_compute_paid_amount",
        readonly=True,
    )

    @api.depends("state", "total_due")
    def _compute_paid_amount(self):
        for line in self:
            line.paid_amount = line.total_due if line.state == "paid" else 0.0

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._sync_paid_date()
        return records

    def write(self, vals):
        result = super().write(vals)
        if "state" in vals or "paid_date" in vals:
            self._sync_paid_date()
        return result

    def _sync_paid_date(self):
        today = fields.Date.context_today(self)
        for line in self:
            if line.state == "paid" and not line.paid_date:
                line.paid_date = today
            elif line.state != "paid" and line.paid_date:
                line.paid_date = False
