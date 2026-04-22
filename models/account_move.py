from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class AccountMove(models.Model):
    _inherit = "account.move"

    is_sacco_adjustment = fields.Boolean(
        string="SACCO Adjustment",
        help="Flag manual journal entries that adjust SACCO balances outside automated operational flows.",
        groups="account.group_account_user",
    )
    adjustment_reason = fields.Text(
        string="Adjustment Reason",
        help="Mandatory justification for SACCO manual adjustments.",
        groups="account.group_account_user",
    )
    manager_approval_id = fields.Many2one(
        "res.users",
        string="Manager Approval",
        readonly=True,
        copy=False,
        help="SACCO manager who signed off the adjustment before posting.",
        groups="account.group_account_user",
    )
    is_sacco_linked_reversal = fields.Boolean(
        string="Linked Reversal",
        readonly=True,
        copy=False,
        help="Technical tag showing that this journal entry participates in a SACCO audit reversal pair.",
    )
    sacco_linked_reversal_id = fields.Many2one(
        "account.move",
        string="Linked Reversal Entry",
        readonly=True,
        copy=False,
    )
    sacco_reversal_error_reason = fields.Text(
        string="SACCO Reversal Error Reason",
        readonly=True,
        copy=False,
    )

    def _check_sacco_adjustment_accounting_access(self):
        if not self.env.user.has_group("account.group_account_user") and not self.env.is_superuser():
            raise ValidationError(_("Only Billing/Accounting users can access SACCO adjustment controls."))

    @api.constrains("is_sacco_adjustment", "adjustment_reason")
    def _check_adjustment_reason(self):
        for move in self:
            if move.is_sacco_adjustment and not move.adjustment_reason:
                raise ValidationError(_("SACCO adjustments require an adjustment reason."))

    def action_signoff_sacco_adjustment(self):
        self._check_sacco_adjustment_accounting_access()
        if not self.env.user.has_group("sacco_base.group_sacco_manager") and not self.env.is_superuser():
            raise ValidationError(_("Only a SACCO manager can sign off SACCO adjustments."))
        for move in self:
            if not move.is_sacco_adjustment:
                raise ValidationError(_("Only SACCO adjustments can be manager-approved."))
            if move.state != "draft":
                raise ValidationError(_("Only draft entries can be manager-approved."))
            if not move.adjustment_reason:
                raise ValidationError(_("Enter the adjustment reason before manager approval."))
            move.manager_approval_id = self.env.user
        return True

    def action_post(self):
        for move in self:
            if move.is_sacco_adjustment:
                move._check_sacco_adjustment_accounting_access()
                if not move.adjustment_reason:
                    raise ValidationError(_("SACCO adjustments require an adjustment reason before posting."))
                if not move.manager_approval_id:
                    raise ValidationError(_("A SACCO manager must sign off this adjustment before posting."))
                if (
                    not move.manager_approval_id.has_group("sacco_base.group_sacco_manager")
                    and not self.env.is_superuser()
                ):
                    raise ValidationError(_("The recorded approver must belong to the SACCO Manager group."))
        return super().action_post()

    def action_sacco_reverse(self):
        self.ensure_one()
        if self.state != "posted":
            raise ValidationError(_("Only posted journal entries can be SACCO-reversed."))
        return {
            "type": "ir.actions.act_window",
            "name": _("SACCO Reverse Entry"),
            "res_model": "sacco.move.reverse.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {
                "default_move_id": self.id,
            },
        }
