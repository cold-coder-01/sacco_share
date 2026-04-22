from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SaccoPeriodClose(models.Model):
    _name = "sacco.period.close"
    _description = "SACCO Period Close"
    _order = "period_end desc, id desc"

    name = fields.Char(compute="_compute_name", store=True)
    company_id = fields.Many2one(
        "res.company",
        string="Branch",
        required=True,
        default=lambda self: self.env.company.id,
    )
    period_end = fields.Date(required=True, default=fields.Date.context_today)
    state = fields.Selection(
        [("draft", "Draft"), ("finalized", "Finalized")],
        default="draft",
        required=True,
        copy=False,
    )
    draft_savings_transaction_count = fields.Integer(compute="_compute_checklist")
    draft_share_count = fields.Integer(compute="_compute_checklist")
    suspense_balance = fields.Monetary(compute="_compute_checklist", currency_field="currency_id")
    unconfirmed_transfer_count = fields.Integer(compute="_compute_checklist")
    checklist_ok = fields.Boolean(compute="_compute_checklist")
    finalized_by = fields.Many2one("res.users", readonly=True, copy=False)
    finalized_on = fields.Datetime(readonly=True, copy=False)
    notes = fields.Text()
    currency_id = fields.Many2one(related="company_id.currency_id", readonly=True)

    _sql_constraints = [
        (
            "sacco_period_close_company_period_unique",
            "unique(company_id, period_end)",
            "A period close record already exists for this branch and period end.",
        ),
    ]

    @api.depends("company_id", "period_end")
    def _compute_name(self):
        for record in self:
            if record.company_id and record.period_end:
                record.name = _("%(company)s Period Close %(date)s") % {
                    "company": record.company_id.display_name,
                    "date": record.period_end,
                }
            else:
                record.name = _("SACCO Period Close")

    @api.depends("company_id", "period_end")
    def _compute_checklist(self):
        SavingsTransaction = self.env["sacco.savings.transaction"]
        Share = self.env["sacco.share"]
        Transfer = self.env["sacco.interbranch.transfer"]
        MoveLine = self.env["account.move.line"]

        for record in self:
            if not record.company_id or not record.period_end:
                record.draft_savings_transaction_count = 0
                record.draft_share_count = 0
                record.suspense_balance = 0.0
                record.unconfirmed_transfer_count = 0
                record.checklist_ok = False
                continue

            record.draft_savings_transaction_count = SavingsTransaction.search_count(
                [
                    ("company_id", "=", record.company_id.id),
                    ("transaction_date", "<=", record.period_end),
                    ("state", "in", ["draft", "pending"]),
                ]
            )
            record.draft_share_count = Share.search_count(
                [
                    ("company_id", "=", record.company_id.id),
                    ("purchase_date", "<=", record.period_end),
                    ("state", "=", "draft"),
                ]
            )
            if record.company_id.suspense_clearing_account_id:
                groups = MoveLine.read_group(
                    [
                        ("company_id", "=", record.company_id.id),
                        ("parent_state", "=", "posted"),
                        ("date", "<=", record.period_end),
                        ("account_id", "=", record.company_id.suspense_clearing_account_id.id),
                    ],
                    ["balance:sum"],
                    [],
                )
                record.suspense_balance = groups[0]["balance_sum"] if groups else 0.0
            else:
                record.suspense_balance = 0.0
            record.unconfirmed_transfer_count = Transfer.search_count(
                [
                    "|",
                    ("from_branch_id", "=", record.company_id.id),
                    ("to_branch_id", "=", record.company_id.id),
                    ("transfer_date", "<=", record.period_end),
                    ("state", "!=", "confirmed"),
                ]
            )
            record.checklist_ok = (
                record.draft_savings_transaction_count == 0
                and record.draft_share_count == 0
                and abs(record.suspense_balance) < 0.005
                and record.unconfirmed_transfer_count == 0
            )

    def action_finalize(self):
        for record in self:
            if record.state == "finalized":
                continue
            if not record.checklist_ok:
                raise ValidationError(
                    _("The period close checklist must be fully clean before finalization.")
                )
            existing_hard_lock = record.company_id.hard_lock_date
            if existing_hard_lock and record.period_end < existing_hard_lock:
                raise ValidationError(
                    _("The hard lock date on %(company)s is already later than this period end.")
                    % {"company": record.company_id.display_name}
                )
            record.company_id.sudo().write(
                {
                    "fiscalyear_lock_date": record.period_end,
                    "hard_lock_date": record.period_end,
                }
            )
            record.write(
                {
                    "state": "finalized",
                    "finalized_by": self.env.user.id,
                    "finalized_on": fields.Datetime.now(),
                }
            )
        return True
