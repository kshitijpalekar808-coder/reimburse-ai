# -*- coding: utf-8 -*-
from odoo import fields, models


class ExpenseClaimApprovalLine(models.Model):
    """
    Tracks the approval state of each step for a specific expense claim.
    Created automatically when an expense is submitted.
    One record per approver per claim.
    """
    _name = 'expense.claim.approval.line'
    _description = 'Expense Claim Approval Step'
    _order = 'sequence asc, id asc'

    claim_id = fields.Many2one(
        comodel_name='expense.claim',
        string='Expense Claim',
        required=True,
        ondelete='cascade',
        index=True,
    )
    sequence = fields.Integer(string='Step', default=10)

    approver_id = fields.Many2one(
        comodel_name='res.users',
        string='Approver',
        required=True,
        ondelete='restrict',
    )
    role_label = fields.Char(
        string='Role / Title',
        help='E.g., "Manager", "Finance", "Director"',
    )

    state = fields.Selection(
        selection=[
            ('pending',   'Pending'),
            ('approved',  'Approved'),
            ('rejected',  'Rejected'),
            ('skipped',   'Skipped (Auto-Approved via Rule)'),
            ('cancelled', 'Cancelled'),
        ],
        string='Status',
        default='pending',
        required=True,
        index=True,
    )

    comment = fields.Text(string='Comment / Reason')
    date_action = fields.Datetime(string='Action Date', readonly=True)
    acted_by_id = fields.Many2one(
        comodel_name='res.users',
        string='Acted By',
        readonly=True,
        help='The user who performed the approve/reject action '
             '(may differ from Approver if an Admin overrode).',
    )

    # Related denormalised fields for list views
    claim_employee_id = fields.Many2one(
        related='claim_id.employee_id',
        string='Employee',
        store=True,
    )
    claim_amount = fields.Monetary(
        related='claim_id.amount_company_currency',
        string='Amount',
        currency_field='claim_currency_id',
        store=True,
    )
    claim_currency_id = fields.Many2one(
        related='claim_id.company_currency_id',
        store=True,
    )
    claim_state = fields.Selection(
        related='claim_id.state',
        string='Claim Status',
        store=True,
    )
