# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ExpenseApprovalConfig(models.Model):
    """
    Admin creates one active config per company.
    Defines the ordered list of approvers and the conditional rules
    that govern when an expense is considered fully approved.
    """
    _name = 'expense.approval.config'
    _description = 'Expense Approval Configuration'
    _rec_name = 'name'

    name = fields.Char(string='Configuration Name', required=True)
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company,
    )
    active = fields.Boolean(
        default=True,
        help='Only one active configuration per company is used. '
             'Deactivate old configs before creating a new one.',
    )
    description = fields.Text(string='Notes')

    approver_line_ids = fields.One2many(
        comodel_name='expense.approval.config.line',
        inverse_name='config_id',
        string='Approval Sequence',
    )

    rule_ids = fields.One2many(
        comodel_name='expense.approval.rule',
        inverse_name='config_id',
        string='Conditional Approval Rules',
    )

    approver_count = fields.Integer(
        string='# Approvers',
        compute='_compute_counts',
    )
    rule_count = fields.Integer(
        string='# Rules',
        compute='_compute_counts',
    )

    @api.depends('approver_line_ids', 'rule_ids')
    def _compute_counts(self):
        for rec in self:
            rec.approver_count = len(rec.approver_line_ids)
            rec.rule_count = len(rec.rule_ids)

    @api.constrains('active', 'company_id')
    def _check_single_active_per_company(self):
        for rec in self:
            if rec.active:
                duplicate = self.search([
                    ('company_id', '=', rec.company_id.id),
                    ('active', '=', True),
                    ('id', '!=', rec.id),
                ])
                if duplicate:
                    raise ValidationError(
                        _('Only one active approval configuration is allowed per company. '
                          'Please deactivate "%s" first.') % duplicate[0].name
                    )

    @api.constrains('approver_line_ids')
    def _check_no_duplicate_approvers(self):
        for rec in self:
            approver_ids = rec.approver_line_ids.mapped('approver_id')
            if len(approver_ids) != len(set(approver_ids.ids)):
                raise ValidationError(_('Each approver can only appear once in the sequence.'))


class ExpenseApprovalConfigLine(models.Model):
    """
    A single step in the approval sequence.
    e.g.: Step 1 → Manager, Step 2 → Finance, Step 3 → Director
    """
    _name = 'expense.approval.config.line'
    _description = 'Approval Sequence Step'
    _order = 'sequence asc, id asc'

    config_id = fields.Many2one(
        comodel_name='expense.approval.config',
        string='Configuration',
        required=True,
        ondelete='cascade',
    )
    sequence = fields.Integer(
        string='Step',
        default=10,
        help='Lower number = earlier in the approval chain.',
    )
    approver_id = fields.Many2one(
        comodel_name='res.users',
        string='Approver',
        required=True,
        domain=[('expense_role', 'in', ['manager', 'admin'])],
    )
    role_label = fields.Char(
        string='Role / Title',
        help='E.g., "Finance", "Director", "CEO" — shown in approval tracking.',
    )
    company_id = fields.Many2one(
        related='config_id.company_id',
        store=True,
    )
