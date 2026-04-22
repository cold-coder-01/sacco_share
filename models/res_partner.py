from odoo import fields, models


class ResPartner(models.Model):
    _inherit = "res.partner"

    share_ids = fields.One2many("sacco.share", "partner_id", string="Share Purchases")
