from collections import defaultdict

from odoo import _, api, fields, models
from odoo.exceptions import UserError, ValidationError


class SaccoDividendWizard(models.TransientModel):
    _name = "sacco.dividend.wizard"
    _description = "SACCO Dividend Wizard"

    start_date = fields.Date(required=True)
    end_date = fields.Date(required=True, default=fields.Date.context_today)
    total_profit = fields.Monetary(required=True)
    auto_capitalize = fields.Boolean(string="Auto Capitalize Dividends")
    currency_id = fields.Many2one(
        "res.currency",
        string="Currency",
        required=True,
        default=lambda self: self.env.company.currency_id.id,
    )
    line_ids = fields.One2many(
        "sacco.dividend.wizard.line",
        "wizard_id",
        string="Dividend Lines",
        readonly=True,
    )
    total_weight = fields.Float(readonly=True)

    @api.constrains("start_date", "end_date")
    def _check_date_range(self):
        for wizard in self:
            if wizard.start_date and wizard.end_date and wizard.end_date < wizard.start_date:
                raise ValidationError(_("End date must be on or after the start date."))

    @api.constrains("total_profit")
    def _check_total_profit(self):
        for wizard in self:
            if wizard.total_profit <= 0:
                raise ValidationError(_("Total profit must be greater than zero."))

    def _compute_dividend_data(self):
        self.ensure_one()
        share_model = self.env["sacco.share"]
        shares = share_model.search(
            [
                ("purchase_date", "<=", self.end_date),
                ("partner_id.is_sacco_member", "=", True),
            ],
            order="partner_id, purchase_date, id",
        )
        if not shares:
            raise UserError(_("No share purchases were found in the selected period."))

        weights_by_partner = defaultdict(float)
        for share in shares:
            effective_start = max(share.purchase_date, self.start_date)
            if effective_start > self.end_date:
                continue
            days_held = (self.end_date - effective_start).days + 1
            weights_by_partner[share.partner_id.id] += share.amount * days_held

        if not weights_by_partner:
            raise UserError(_("No member shares overlap with the selected dividend period."))

        total_weight = sum(weights_by_partner.values())
        if not total_weight:
            raise UserError(_("The total time-weighted share balance is zero."))

        partners = self.env["res.partner"].browse(weights_by_partner.keys())
        return [
            {
                "partner_id": partner.id,
                "weight": weights_by_partner[partner.id],
                "dividend_amount": (weights_by_partner[partner.id] / total_weight) * self.total_profit,
            }
            for partner in partners
        ], total_weight

    def action_calculate(self):
        self.ensure_one()
        line_commands, total_weight = self._build_line_commands()
        self.write(
            {
                "line_ids": [fields.Command.clear(), *line_commands],
                "total_weight": total_weight,
            }
        )
        return {
            "type": "ir.actions.act_window",
            "res_model": "sacco.dividend.wizard",
            "res_id": self.id,
            "view_mode": "form",
            "target": "new",
        }

    def _build_line_commands(self):
        dividend_data, total_weight = self._compute_dividend_data()
        commands = [
            fields.Command.create(
                {
                    "partner_id": entry["partner_id"],
                    "weight": entry["weight"],
                    "dividend_amount": entry["dividend_amount"],
                    "currency_id": self.currency_id.id,
                }
            )
            for entry in dividend_data
        ]
        return commands, total_weight

    def action_confirm(self):
        self.ensure_one()
        if not self.line_ids:
            line_commands, total_weight = self._build_line_commands()
            self.write(
                {
                    "line_ids": [fields.Command.clear(), *line_commands],
                    "total_weight": total_weight,
                }
            )

        if self.auto_capitalize:
            share_vals = []
            for line in self.line_ids.filtered(lambda l: l.dividend_amount > 0):
                share_vals.append(
                    {
                        "partner_id": line.partner_id.id,
                        "amount": line.dividend_amount,
                        "purchase_date": self.end_date,
                        "currency_id": self.currency_id.id,
                        "company_id": self.env.company.id,
                    }
                )
            if share_vals:
                shares = self.env["sacco.share"].create(share_vals)
                shares.action_confirm()
        else:
            for line in self.line_ids.filtered(lambda l: l.dividend_amount > 0):
                line.partner_id.message_post(
                    body=_(
                        "Dividend earned for %(start)s to %(end)s: %(amount)s",
                        start=fields.Date.to_string(self.start_date),
                        end=fields.Date.to_string(self.end_date),
                        amount=f"{line.dividend_amount:,.2f}",
                    )
                )

        return {"type": "ir.actions.act_window_close"}


class SaccoDividendWizardLine(models.TransientModel):
    _name = "sacco.dividend.wizard.line"
    _description = "SACCO Dividend Wizard Line"
    _order = "dividend_amount desc, partner_id"

    wizard_id = fields.Many2one("sacco.dividend.wizard", required=True, ondelete="cascade")
    partner_id = fields.Many2one("res.partner", string="Member", required=True, readonly=True)
    weight = fields.Float(readonly=True, digits=(16, 2))
    dividend_amount = fields.Monetary(readonly=True)
    currency_id = fields.Many2one("res.currency", required=True, readonly=True)
