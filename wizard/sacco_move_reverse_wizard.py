from odoo import _, fields, models
from odoo.exceptions import ValidationError


class SaccoMoveReverseWizard(models.TransientModel):
    _name = "sacco.move.reverse.wizard"
    _description = "SACCO Move Reverse Wizard"

    move_id = fields.Many2one("account.move", required=True, readonly=True)
    reversal_date = fields.Date(required=True, default=fields.Date.context_today)
    error_reason = fields.Text(required=True)

    def action_reverse(self):
        self.ensure_one()
        if self.move_id.state != "posted":
            raise ValidationError(_("Only posted entries can be SACCO-reversed."))
        reverse_move = self.move_id._reverse_moves(
            default_values_list=[
                {
                    "date": self.reversal_date,
                    "ref": _("SACCO reversal of %(ref)s") % {"ref": self.move_id.display_name},
                }
            ],
            cancel=True,
        )
        self.move_id.write(
            {
                "is_sacco_linked_reversal": True,
                "sacco_linked_reversal_id": reverse_move.id,
                "sacco_reversal_error_reason": self.error_reason,
            }
        )
        reverse_move.write(
            {
                "is_sacco_linked_reversal": True,
                "sacco_linked_reversal_id": self.move_id.id,
                "sacco_reversal_error_reason": self.error_reason,
            }
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Linked Reversal Entry"),
            "res_model": "account.move",
            "res_id": reverse_move.id,
            "view_mode": "form",
            "target": "current",
        }
