from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class SaccoInterbranchTransfer(models.Model):
    _name = "sacco.interbranch.transfer"
    _description = "SACCO Inter-Branch Transfer"
    _order = "create_date desc, id desc"

    name = fields.Char(
        string="Reference",
        required=True,
        copy=False,
        readonly=True,
        default=lambda self: _("New"),
    )
    from_branch_id = fields.Many2one(
        "res.company",
        string="From Branch",
        required=True,
        ondelete="restrict",
    )
    to_branch_id = fields.Many2one(
        "res.company",
        string="To Branch",
        required=True,
        ondelete="restrict",
    )
    amount = fields.Monetary(required=True)
    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    transfer_date = fields.Date(
        string="Transfer Date",
        required=True,
        default=fields.Date.context_today,
    )
    state = fields.Selection(
        [("draft", "Draft"), ("transit", "Transit"), ("confirmed", "Confirmed")],
        default="draft",
        required=True,
        copy=False,
    )
    transit_move_id = fields.Many2one(
        "account.move",
        string="Transit Journal Entry",
        readonly=True,
        copy=False,
    )
    confirmation_move_id = fields.Many2one(
        "account.move",
        string="Confirmation Journal Entry",
        readonly=True,
        copy=False,
    )

    _sql_constraints = [
        ("interbranch_amount_positive", "CHECK(amount > 0)", "Transfer amount must be greater than zero."),
    ]

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", _("New")) == _("New"):
                vals["name"] = self.env["ir.sequence"].next_by_code("sacco.interbranch.transfer") or _("New")
        return super().create(vals_list)

    @api.constrains("from_branch_id", "to_branch_id", "amount")
    def _check_transfer_setup(self):
        for transfer in self:
            if transfer.from_branch_id == transfer.to_branch_id:
                raise ValidationError(_("The source and destination branches must be different."))
            if transfer.amount <= 0:
                raise ValidationError(_("Transfer amount must be greater than zero."))

    def _prepare_analytic_distribution(self, analytic_account):
        if not analytic_account:
            return False
        return {str(analytic_account.id): 100.0}

    def _prepare_move_line_vals(self, account, debit, credit, analytic_account):
        values = {
            "name": self.name,
            "account_id": account.id,
            "debit": debit,
            "credit": credit,
        }
        analytic_distribution = self._prepare_analytic_distribution(analytic_account)
        if analytic_distribution:
            values["analytic_distribution"] = analytic_distribution
        return values

    def _ensure_branch_configuration(self, branch):
        if not branch.sacco_journal_id:
            raise UserError(
                _("Configure a SACCO Journal on %(branch)s before processing inter-branch transfers.")
                % {"branch": branch.display_name}
            )
        if not branch.sacco_journal_id.default_account_id:
            raise UserError(
                _("Configure a default cash account on the SACCO Journal for %(branch)s.")
                % {"branch": branch.display_name}
            )
        if not branch.interbranch_clearing_account_id:
            raise UserError(
                _("Configure an Inter-Branch Clearing Account on %(branch)s.")
                % {"branch": branch.display_name}
            )

    def _create_branch_move(self, branch, debit_account, credit_account, analytic_account):
        self.ensure_one()
        self._ensure_branch_configuration(branch)
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": self.transfer_date,
                "journal_id": branch.sacco_journal_id.id,
                "company_id": branch.id,
                "ref": self.name,
                "line_ids": [
                    fields.Command.create(
                        self._prepare_move_line_vals(
                            debit_account,
                            self.amount,
                            0.0,
                            analytic_account,
                        )
                    ),
                    fields.Command.create(
                        self._prepare_move_line_vals(
                            credit_account,
                            0.0,
                            self.amount,
                            analytic_account,
                        )
                    ),
                ],
            }
        )
        move.action_post()
        return move

    def action_mark_transit(self):
        for transfer in self:
            if transfer.state != "draft":
                raise UserError(_("Only draft transfers can be sent to transit."))
            move = transfer._create_branch_move(
                transfer.from_branch_id,
                transfer.from_branch_id.interbranch_clearing_account_id,
                transfer.from_branch_id.sacco_journal_id.default_account_id,
                transfer.from_branch_id.branch_analytic_account_id,
            )
            transfer.write(
                {
                    "state": "transit",
                    "transit_move_id": move.id,
                }
            )
        return True

    def action_confirm(self):
        for transfer in self:
            if transfer.state != "transit":
                raise UserError(_("Only in-transit transfers can be confirmed."))
            move = transfer._create_branch_move(
                transfer.to_branch_id,
                transfer.to_branch_id.sacco_journal_id.default_account_id,
                transfer.to_branch_id.interbranch_clearing_account_id,
                transfer.to_branch_id.branch_analytic_account_id,
            )
            transfer.write(
                {
                    "state": "confirmed",
                    "confirmation_move_id": move.id,
                }
            )
        return True

    def action_view_transit_move(self):
        self.ensure_one()
        if not self.transit_move_id:
            raise UserError(_("No transit move has been created yet."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Transit Journal Entry"),
            "res_model": "account.move",
            "res_id": self.transit_move_id.id,
            "view_mode": "form",
        }

    def action_view_confirmation_move(self):
        self.ensure_one()
        if not self.confirmation_move_id:
            raise UserError(_("No confirmation move has been created yet."))
        return {
            "type": "ir.actions.act_window",
            "name": _("Confirmation Journal Entry"),
            "res_model": "account.move",
            "res_id": self.confirmation_move_id.id,
            "view_mode": "form",
        }
