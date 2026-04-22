from odoo import _, api, fields, models
from odoo.exceptions import ValidationError


class SaccoJournalTemplate(models.Model):
    _name = "sacco.journal.template"
    _description = "SACCO Journal Template"
    _order = "name"

    name = fields.Char(required=True)
    company_id = fields.Many2one(
        "res.company",
        string="Branch",
        required=True,
        default=lambda self: self.env.company.id,
    )
    journal_id = fields.Many2one(
        "account.journal",
        string="Journal",
        required=True,
        domain="[('company_id', '=', company_id)]",
    )
    analytic_account_id = fields.Many2one(
        "account.analytic.account",
        string="Branch Analytic Account",
        domain="[('company_id', 'in', (False, company_id))]",
    )
    base_amount = fields.Monetary(
        string="Base Amount",
        required=True,
        default=100.0,
    )
    currency_id = fields.Many2one(
        "res.currency",
        related="company_id.currency_id",
        readonly=True,
    )
    line_ids = fields.One2many(
        "sacco.journal.template.line",
        "template_id",
        string="Template Lines",
    )

    @api.constrains("base_amount", "line_ids", "line_ids.entry_type", "line_ids.ratio")
    def _check_template_balance(self):
        for template in self:
            if template.base_amount <= 0:
                raise ValidationError(_("The base amount must be greater than zero."))
            debit_total = sum(template.line_ids.filtered(lambda line: line.entry_type == "debit").mapped("ratio"))
            credit_total = sum(template.line_ids.filtered(lambda line: line.entry_type == "credit").mapped("ratio"))
            if template.line_ids and (round(debit_total, 6) != 100.0 or round(credit_total, 6) != 100.0):
                raise ValidationError(
                    _("Debit ratios and credit ratios must each total exactly 100%%.")
                )

    def action_generate_entry(self):
        self.ensure_one()
        self._check_template_balance()
        analytic_distribution = (
            {str(self.analytic_account_id.id): 100.0} if self.analytic_account_id else False
        )
        move = self.env["account.move"].create(
            {
                "move_type": "entry",
                "date": fields.Date.context_today(self),
                "journal_id": self.journal_id.id,
                "company_id": self.company_id.id,
                "ref": self.name,
                "line_ids": [
                    fields.Command.create(
                        {
                            "name": line.label or self.name,
                            "account_id": line.account_id.id,
                            "debit": self.base_amount * (line.ratio / 100.0) if line.entry_type == "debit" else 0.0,
                            "credit": self.base_amount * (line.ratio / 100.0) if line.entry_type == "credit" else 0.0,
                            "analytic_distribution": analytic_distribution,
                        }
                    )
                    for line in self.line_ids
                ],
            }
        )
        return {
            "type": "ir.actions.act_window",
            "name": _("Generated Journal Entry"),
            "res_model": "account.move",
            "res_id": move.id,
            "view_mode": "form",
        }


class SaccoJournalTemplateLine(models.Model):
    _name = "sacco.journal.template.line"
    _description = "SACCO Journal Template Line"
    _order = "sequence, id"

    sequence = fields.Integer(default=10)
    template_id = fields.Many2one(
        "sacco.journal.template",
        required=True,
        ondelete="cascade",
    )
    company_id = fields.Many2one(
        "res.company",
        related="template_id.company_id",
        readonly=True,
        store=True,
    )
    label = fields.Char()
    account_id = fields.Many2one(
        "account.account",
        required=True,
        domain="[('company_ids', 'in', company_id), ('deprecated', '=', False)]",
    )
    entry_type = fields.Selection(
        [("debit", "Debit"), ("credit", "Credit")],
        required=True,
        default="debit",
    )
    ratio = fields.Float(
        string="Ratio (%)",
        required=True,
        default=100.0,
    )

    @api.constrains("ratio")
    def _check_ratio(self):
        for line in self:
            if line.ratio <= 0:
                raise ValidationError(_("Template line ratios must be greater than zero."))
