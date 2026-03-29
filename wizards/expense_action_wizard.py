# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import UserError


class ExpenseActionWizard(models.TransientModel):
    """
    Simple wizard for approve/reject actions so the approver
    can add a comment before confirming.
    """
    _name = 'expense.action.wizard'
    _description = 'Approve / Reject Expense'

    claim_id = fields.Many2one(
        comodel_name='expense.claim',
        string='Expense Claim',
        required=True,
        ondelete='cascade',
    )
    action = fields.Selection(
        selection=[
            ('approve', 'Approve'),
            ('reject',  'Reject'),
        ],
        string='Action',
        required=True,
        default='approve',
    )
    comment = fields.Text(
        string='Comment / Reason',
        help='Optional comment for approval, or mandatory reason for rejection.',
    )

    # Read-only summary fields shown to the approver
    claim_name = fields.Char(related='claim_id.name', string='Reference')
    claim_employee = fields.Many2one(related='claim_id.employee_id', string='Employee')
    claim_amount = fields.Monetary(
        related='claim_id.amount_company_currency',
        string='Amount',
        currency_field='claim_currency_id',
    )
    claim_currency_id = fields.Many2one(related='claim_id.company_currency_id')
    claim_category = fields.Many2one(related='claim_id.category_id', string='Category')
    claim_date = fields.Date(related='claim_id.date', string='Expense Date')
    claim_description = fields.Text(related='claim_id.description', string='Description')

    @api.constrains('action', 'comment')
    def _check_rejection_has_reason(self):
        for rec in self:
            if rec.action == 'reject' and not (rec.comment or '').strip():
                raise UserError(_('A reason is required when rejecting an expense.'))

    def action_confirm(self):
        self.ensure_one()
        if self.action == 'approve':
            self.claim_id._do_approve(comment=self.comment or '')
        else:
            self.claim_id._do_reject(reason=self.comment or '')
        return {'type': 'ir.actions.act_window_close'}
