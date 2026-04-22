from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    branch_analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Branch Analytic Account",
        domain="[('company_id', 'in', (False, id))]",
        help="Default analytic account used to tag SACCO journal lines for this branch.",
    )
    savings_liability_account_id = fields.Many2one(
        "account.account",
        string="Savings Liability Account",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Liability account credited when approved SACCO savings deposits are posted.",
    )
    loan_asset_account_id = fields.Many2one(
        "account.account",
        string="Loan Asset Account",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Receivable asset account debited when a SACCO loan is disbursed.",
    )
    share_capital_account_id = fields.Many2one(
        "account.account",
        string="Share Capital Account",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Equity account credited when SACCO shares are confirmed.",
    )
    fee_income_account_id = fields.Many2one(
        "account.account",
        string="Fee Income Account",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Income account credited when SACCO fees are confirmed.",
    )
    interbranch_clearing_account_id = fields.Many2one(
        "account.account",
        string="Inter-Branch Clearing Account",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Clearing account used while cash is in transit between SACCO branches.",
    )
    suspense_clearing_account_id = fields.Many2one(
        "account.account",
        string="Suspense Clearing Account",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Temporary liability account credited when statement receipts cannot yet be matched to a member.",
    )
    loan_interest_receivable_account_id = fields.Many2one(
        "account.account",
        string="Loan Interest Receivable",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Receivable account debited when monthly loan interest is accrued.",
    )
    loan_interest_income_account_id = fields.Many2one(
        "account.account",
        string="Loan Interest Income",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Income account credited when monthly loan interest is accrued.",
    )
    loan_loss_allowance_account_id = fields.Many2one(
        "account.account",
        string="Loan Loss Allowance Account",
        domain="[('company_ids', 'in', id), ('deprecated', '=', False)]",
        help="Provision account used in the PEARLS protection ratio.",
    )
    sacco_journal_id = fields.Many2one(
        "account.journal",
        string="SACCO Journal",
        domain="[('company_id', '=', id), ('type', 'in', ('cash', 'bank', 'general'))]",
        help="Journal used by the SACCO accounting bridge for automatic journal entries.",
    )
