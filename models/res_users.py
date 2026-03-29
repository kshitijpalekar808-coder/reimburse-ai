# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ResUsers(models.Model):
    _inherit = 'res.users'

    expense_role = fields.Selection(
        selection=[
            ('employee', 'Employee'),
            ('manager', 'Manager'),
            ('admin', 'Admin'),
        ],
        string='Expense Role',
        default='employee',
        required=True,
        tracking=True,
        help='Controls what the user can do in the Expense Reimbursement module.',
    )

    expense_manager_id = fields.Many2one(
        comodel_name='res.users',
        string='Expense Manager',
        domain=[('expense_role', 'in', ['manager', 'admin'])],
        help='The manager who will be asked to approve this employee\'s expenses first '
             'if that manager has "Is Manager Approver" enabled.',
    )

    is_manager_approver = fields.Boolean(
        string='Is Manager Approver',
        default=False,
        help='If enabled, this manager will be inserted as the FIRST approver '
             'for any expense submitted by their team members, before the standard '
             'approval sequence runs.',
    )

    # Reverse relation — who are this manager's team members?
    managed_employee_ids = fields.One2many(
        comodel_name='res.users',
        inverse_name='expense_manager_id',
        string='Team Members',
    )

    # ------------------------------------------------------------------ #
    #  Role assignment helpers                                            #
    # ------------------------------------------------------------------ #

    def action_set_role_employee(self):
        for user in self:
            user.expense_role = 'employee'
            user.is_manager_approver = False

    def action_set_role_manager(self):
        for user in self:
            user.expense_role = 'manager'

    def action_set_role_admin(self):
        for user in self:
            user.expense_role = 'admin'

    # ------------------------------------------------------------------ #
    #  Constraints                                                        #
    # ------------------------------------------------------------------ #

    @api.constrains('is_manager_approver', 'expense_role')
    def _check_manager_approver_role(self):
        for user in self:
            if user.is_manager_approver and user.expense_role not in ('manager', 'admin'):
                raise ValidationError(
                    _('Only users with the Manager or Admin role can be set as Manager Approver.')
                )

    @api.constrains('expense_manager_id')
    def _check_no_self_manager(self):
        for user in self:
            if user.expense_manager_id == user:
                raise ValidationError(_('A user cannot be their own expense manager.'))
