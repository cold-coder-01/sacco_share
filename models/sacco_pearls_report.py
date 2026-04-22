from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SaccoPearlsReport(models.Model):
    _name = "sacco.pearls.report"
    _description = "SACCO PEARLS Report"
    _order = "date_to desc, id desc"

    name = fields.Char(
        string="Name",
        compute="_compute_name",
        store=True,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Branch",
        required=True,
        default=lambda self: self.env.company,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        readonly=True,
    )
    date_from = fields.Date(
        string="From",
        required=True,
        default=lambda self: self._default_date_from(),
    )
    date_to = fields.Date(
        string="To",
        required=True,
        default=fields.Date.context_today,
    )
    total_savings = fields.Monetary(
        string="Total Savings",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    total_loans = fields.Monetary(
        string="Total Loans",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    total_members = fields.Integer(
        string="Total Members",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    net_profit = fields.Monetary(
        string="Net Profit",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    liquid_assets = fields.Monetary(
        string="Liquid Assets",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    short_term_payables = fields.Monetary(
        string="Short-term Payables",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    total_assets = fields.Monetary(
        string="Total Assets",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    total_assets_last_year = fields.Monetary(
        string="Total Assets Last Year",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    total_deposits = fields.Monetary(
        string="Total Deposits",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    outstanding_portfolio = fields.Monetary(
        string="Outstanding Loan Portfolio",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    par30_amount = fields.Monetary(
        string="PAR30 Amount",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    delinquent_loans_90 = fields.Monetary(
        string="Delinquent Loans > 90 Days",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    allowance_for_loan_losses = fields.Monetary(
        string="Allowance for Loan Losses",
        currency_field="currency_id",
        compute="_compute_metrics",
        store=True,
        readonly=True,
    )
    protection_ratio = fields.Float(
        string="Protection Ratio",
        compute="_compute_metrics",
        store=True,
        readonly=True,
        digits=(16, 4),
    )
    liquidity_ratio = fields.Float(
        string="Liquidity Ratio",
        compute="_compute_metrics",
        store=True,
        readonly=True,
        digits=(16, 4),
    )
    growth_ratio = fields.Float(
        string="Growth Ratio (%)",
        compute="_compute_metrics",
        store=True,
        readonly=True,
        digits=(16, 2),
    )
    par30_ratio = fields.Float(
        string="PAR30 Ratio (%)",
        compute="_compute_metrics",
        store=True,
        readonly=True,
        digits=(16, 2),
    )
    savings_trend_line_ids = fields.One2many(
        "sacco.pearls.report.savings.trend",
        "report_id",
        string="Savings Trend Lines",
        readonly=True,
        copy=False,
    )
    loan_trend_line_ids = fields.One2many(
        "sacco.pearls.report.loan.trend",
        "report_id",
        string="Loan Trend Lines",
        readonly=True,
        copy=False,
    )

    @api.model
    def _default_date_from(self):
        today = fields.Date.context_today(self)
        return today.replace(day=1) - relativedelta(months=11)

    @api.depends("company_id", "date_from", "date_to")
    def _compute_name(self):
        for report in self:
            if report.date_from and report.date_to:
                report.name = _("%(company)s Executive Dashboard %(start)s to %(end)s") % {
                    "company": report.company_id.display_name,
                    "start": report.date_from,
                    "end": report.date_to,
                }
            else:
                report.name = _("Executive Dashboard")

    @api.constrains("date_from", "date_to")
    def _check_period(self):
        for report in self:
            if report.date_from and report.date_to and report.date_from > report.date_to:
                raise ValidationError(_("The start date must be earlier than or equal to the end date."))

    @api.depends("company_id", "date_from", "date_to", "company_id.loan_loss_allowance_account_id")
    def _compute_metrics(self):
        for report in self:
            report.total_savings = report._get_total_savings()
            report.total_loans = report._get_total_loans()
            report.total_members = report._get_total_members()
            report.net_profit = report._get_net_profit()
            report.liquid_assets = report._get_balance_for_account_types(["asset_cash"], as_of=report.date_to)
            report.short_term_payables = report._get_balance_for_account_types(
                ["liability_current", "liability_payable"],
                as_of=report.date_to,
            )
            report.total_assets = report._get_balance_for_account_types(
                ["asset_cash", "asset_receivable", "asset_current", "asset_non_current", "asset_prepayments"],
                as_of=report.date_to,
            )
            report.total_assets_last_year = report._get_balance_for_account_types(
                ["asset_cash", "asset_receivable", "asset_current", "asset_non_current", "asset_prepayments"],
                as_of=report.date_to - relativedelta(months=12),
            )
            report.total_deposits = report._get_total_deposits()
            report.outstanding_portfolio = report._get_outstanding_portfolio()
            report.par30_amount = report._get_portfolio_at_risk(days=30)
            report.delinquent_loans_90 = report._get_portfolio_at_risk(days=90)
            report.allowance_for_loan_losses = report._get_allowance_for_loan_losses()
            report.protection_ratio = (
                report.allowance_for_loan_losses / report.delinquent_loans_90
                if report.delinquent_loans_90
                else 0.0
            )
            report.liquidity_ratio = (
                (report.liquid_assets - report.short_term_payables) / report.total_deposits
                if report.total_deposits
                else 0.0
            )
            report.growth_ratio = (
                ((report.total_assets - report.total_assets_last_year) / report.total_assets_last_year) * 100.0
                if report.total_assets_last_year
                else 0.0
            )
            report.par30_ratio = (
                (report.par30_amount / report.outstanding_portfolio) * 100.0
                if report.outstanding_portfolio
                else 0.0
            )

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._sync_trend_lines()
        return records

    def write(self, vals):
        result = super().write(vals)
        if {"company_id", "date_from", "date_to"} & set(vals):
            self._sync_trend_lines()
        return result

    def _aml_domain(self, as_of=False, between=False):
        self.ensure_one()
        domain = [
            ("parent_state", "=", "posted"),
            ("display_type", "=", False),
            ("company_id", "=", self.company_id.id),
        ]
        if as_of:
            domain.append(("date", "<=", as_of))
        if between:
            domain.extend(
                [
                    ("date", ">=", self.date_from),
                    ("date", "<=", self.date_to),
                ]
            )
        return domain

    def _sum_balances(self, domain):
        lines = self.env["account.move.line"].search(domain)
        return sum(lines.mapped("balance"))

    def _get_balance_for_account_types(self, account_types, as_of):
        domain = self._aml_domain(as_of=as_of)
        domain.append(("account_id.account_type", "in", account_types))
        return abs(self._sum_balances(domain))

    def _get_allowance_for_loan_losses(self):
        self.ensure_one()
        account = self.company_id.loan_loss_allowance_account_id
        if not account:
            return 0.0
        domain = self._aml_domain(as_of=self.date_to)
        domain.append(("account_id", "=", account.id))
        return abs(self._sum_balances(domain))

    def _get_total_deposits(self):
        self.ensure_one()
        domain = self._aml_domain(as_of=self.date_to)
        domain.append(("account_id.code", "in", ["210100", "210200", "210300"]))
        return abs(self._sum_balances(domain))

    def _get_total_savings(self):
        return self._get_total_deposits()

    def _get_total_loans(self):
        self.ensure_one()
        domain = [
            ("company_id", "=", self.company_id.id),
            ("state", "in", ["approved", "disbursed", "closed"]),
        ]
        if "disbursement_date" in self.env["sacco.loan"]._fields:
            domain.extend(["|", ("disbursement_date", "=", False), ("disbursement_date", "<=", self.date_to)])
        return sum(self.env["sacco.loan"].search(domain).mapped("outstanding_balance"))

    def _get_total_members(self):
        self.ensure_one()
        return self.env["res.partner"].search_count(
            [
                ("is_sacco_member", "=", True),
                ("member_status", "=", "active"),
                "|",
                ("branch_id", "=", self.company_id.id),
                ("company_id", "=", self.company_id.id),
            ]
        )

    def _get_net_profit(self):
        self.ensure_one()
        domain = self._aml_domain(between=True)
        domain.append(
            (
                "account_id.account_type",
                "in",
                ["income", "income_other", "expense", "expense_depreciation", "expense_direct_cost"],
            )
        )
        return -self._sum_balances(domain)

    def _loan_domain_for_period(self):
        self.ensure_one()
        domain = [
            ("loan_id.company_id", "=", self.company_id.id),
            ("loan_id.state", "in", ["disbursed", "closed"]),
            ("state", "in", ["pending", "overdue"]),
        ]
        if "disbursement_date" in self.env["sacco.loan"]._fields:
            domain.extend(["|", ("loan_id.disbursement_date", "=", False), ("loan_id.disbursement_date", "<=", self.date_to)])
        return domain

    def _get_outstanding_portfolio(self):
        self.ensure_one()
        domain = self._loan_domain_for_period()
        return sum(self.env["sacco.loan.repayment.line"].search(domain).mapped("principal"))

    def _get_portfolio_at_risk(self, days):
        self.ensure_one()
        cutoff = self.date_to - relativedelta(days=days)
        overdue_lines = self.env["sacco.loan.repayment.line"].search(
            self._loan_domain_for_period() + [("date", "<", cutoff)]
        )
        loans = overdue_lines.mapped("loan_id")
        return sum(loans.mapped("outstanding_principal"))

    def action_view_total_savings(self):
        self.ensure_one()
        action = self.env.ref("sacco_savings.action_sacco_savings_accounts").sudo().read()[0]
        action["domain"] = [("company_id", "=", self.company_id.id)]
        return action

    def action_view_total_loans(self):
        self.ensure_one()
        action = self.env.ref("sacco_loan.action_sacco_loans").sudo().read()[0]
        action["domain"] = [
            ("company_id", "=", self.company_id.id),
            ("state", "in", ["approved", "disbursed", "closed"]),
        ]
        return action

    def action_view_total_members(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Members"),
            "res_model": "res.partner",
            "view_mode": "list,form",
            "domain": [
                ("is_sacco_member", "=", True),
                ("member_status", "=", "active"),
                "|",
                ("branch_id", "=", self.company_id.id),
                ("company_id", "=", self.company_id.id),
            ],
        }

    def action_view_par30_loans(self):
        self.ensure_one()
        overdue_cutoff = self.date_to - relativedelta(days=30)
        overdue_loans = self.env["sacco.loan.repayment.line"].search(
            self._loan_domain_for_period() + [("date", "<", overdue_cutoff)]
        ).mapped("loan_id")
        action = self.env.ref("sacco_loan.action_sacco_loans").sudo().read()[0]
        action["domain"] = [("id", "in", overdue_loans.ids)]
        return action

    def action_view_net_profit_entries(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Profit and Loss Entries"),
            "res_model": "account.move.line",
            "view_mode": "list,form",
            "domain": self._aml_domain(between=True)
            + [
                (
                    "account_id.account_type",
                    "in",
                    ["income", "income_other", "expense", "expense_depreciation", "expense_direct_cost"],
                )
            ],
        }

    def action_open_savings_trend(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Monthly Savings vs Withdrawals"),
            "res_model": "sacco.pearls.report.savings.trend",
            "view_mode": "graph,list",
            "domain": [("report_id", "=", self.id)],
        }

    def action_open_loan_trend(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Loan Disbursement vs Repayment"),
            "res_model": "sacco.pearls.report.loan.trend",
            "view_mode": "graph,list",
            "domain": [("report_id", "=", self.id)],
        }

    def action_refresh_dashboard(self):
        self._compute_metrics()
        self._sync_trend_lines()
        return True

    def _sync_trend_lines(self):
        for report in self:
            report.write(
                {
                    "savings_trend_line_ids": [
                        fields.Command.clear(),
                        *report._prepare_savings_trend_commands(),
                    ],
                    "loan_trend_line_ids": [
                        fields.Command.clear(),
                        *report._prepare_loan_trend_commands(),
                    ],
                }
            )

    def _prepare_savings_trend_commands(self):
        self.ensure_one()
        totals = {}
        transactions = self.env["sacco.savings.transaction"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("state", "=", "approved"),
                ("transaction_date", ">=", self.date_from),
                ("transaction_date", "<=", self.date_to),
            ]
        )
        for transaction in transactions:
            month = transaction.transaction_date.replace(day=1)
            key = (month, transaction.type)
            totals[key] = totals.get(key, 0.0) + transaction.amount
        return [
            fields.Command.create(
                {
                    "month": month,
                    "movement_type": movement_type,
                    "amount": amount,
                }
            )
            for (month, movement_type), amount in sorted(totals.items())
        ]

    def _prepare_loan_trend_commands(self):
        self.ensure_one()
        totals = {}
        loans = self.env["sacco.loan"].search(
            [
                ("company_id", "=", self.company_id.id),
                ("state", "in", ["disbursed", "closed"]),
                ("disbursement_date", ">=", self.date_from),
                ("disbursement_date", "<=", self.date_to),
            ]
        )
        for loan in loans:
            month = loan.disbursement_date.replace(day=1)
            key = (month, "disbursement")
            totals[key] = totals.get(key, 0.0) + loan.requested_amount

        repayment_lines = self.env["sacco.loan.repayment.line"].search(
            [
                ("loan_id.company_id", "=", self.company_id.id),
                ("state", "=", "paid"),
                ("paid_date", ">=", self.date_from),
                ("paid_date", "<=", self.date_to),
            ]
        )
        for line in repayment_lines:
            month = line.paid_date.replace(day=1)
            key = (month, "repayment")
            totals[key] = totals.get(key, 0.0) + line.paid_amount

        return [
            fields.Command.create(
                {
                    "month": month,
                    "movement_type": movement_type,
                    "amount": amount,
                }
            )
            for (month, movement_type), amount in sorted(totals.items())
        ]


class SaccoPearlsReportSavingsTrend(models.Model):
    _name = "sacco.pearls.report.savings.trend"
    _description = "SACCO PEARLS Savings Trend"
    _order = "month, movement_type"

    report_id = fields.Many2one(
        "sacco.pearls.report",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        "res.company",
        related="report_id.company_id",
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="report_id.currency_id",
        readonly=True,
    )
    month = fields.Date(required=True)
    movement_type = fields.Selection(
        [
            ("deposit", "Savings"),
            ("withdrawal", "Withdrawals"),
        ],
        required=True,
    )
    amount = fields.Monetary(currency_field="currency_id", required=True)


class SaccoPearlsReportLoanTrend(models.Model):
    _name = "sacco.pearls.report.loan.trend"
    _description = "SACCO PEARLS Loan Trend"
    _order = "month, movement_type"

    report_id = fields.Many2one(
        "sacco.pearls.report",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        "res.company",
        related="report_id.company_id",
        store=True,
        readonly=True,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="report_id.currency_id",
        readonly=True,
    )
    month = fields.Date(required=True)
    movement_type = fields.Selection(
        [
            ("disbursement", "Disbursement"),
            ("repayment", "Repayment"),
        ],
        required=True,
    )
    amount = fields.Monetary(currency_field="currency_id", required=True)
