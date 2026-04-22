from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class SaccoShare(models.Model):
    _name = "sacco.share"
    _inherit = ["sacco.accounting.bridge"]
    _description = "SACCO Share"
    _order = "purchase_date desc, id desc"

    partner_id = fields.Many2one(
        "res.partner",
        string="Member",
        required=True,
        ondelete="restrict",
        domain="[('is_sacco_member', '=', True)]",
    )
    amount = fields.Monetary(required=True)
    purchase_date = fields.Date(required=True, default=fields.Date.context_today)
    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    company_id = fields.Many2one(
        "res.company",
        string="Company",
        required=True,
        default=lambda self: self.env.company.id,
    )
    state = fields.Selection(
        [("draft", "Draft"), ("confirmed", "Confirmed")],
        string="Status",
        default="draft",
        required=True,
        readonly=True,
        copy=False,
    )
    move_id = fields.Many2one(
        "account.move",
        string="Journal Entry",
        readonly=True,
        copy=False,
    )

    @api.constrains("amount")
    def _check_amount_positive(self):
        for record in self:
            if record.amount <= 0:
                raise ValidationError("Share amount must be greater than zero.")

    @api.constrains("partner_id")
    def _check_member_partner(self):
        for record in self:
            if record.partner_id and not record.partner_id.is_sacco_member:
                raise ValidationError("Shares can only be assigned to SACCO members.")

    def action_confirm(self):
        for record in self.filtered(lambda share: share.state != "confirmed"):
            if not record.company_id.share_capital_account_id:
                raise UserError(
                    "Configure the Share Capital Account on %s before confirming shares."
                    % record.company_id.display_name
                )
            label = "Share Capital - %s" % record.partner_id.display_name
            move = record._create_sacco_journal_entry(
                record._get_sacco_cash_account(),
                record.company_id.share_capital_account_id,
                record.amount,
                label,
            )
            record.write(
                {
                    "state": "confirmed",
                    "move_id": move.id,
                }
            )
        return True
