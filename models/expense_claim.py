# -*- coding: utf-8 -*-
import logging
import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError, ValidationError

_logger = logging.getLogger(__name__)

EXPENSE_STATES = [
    ('draft',          'Draft'),
    ('submitted',      'Submitted'),
    ('under_approval', 'Under Approval'),
    ('approved',       'Approved'),
    ('rejected',       'Rejected'),
    ('cancelled',      'Cancelled'),
]


class ExpenseClaim(models.Model):
    _name = 'expense.claim'
    _description = 'Expense Claim'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date desc, id desc'
    _rec_name = 'name'

    # ------------------------------------------------------------------ #
    #  Basic Info                                                         #
    # ------------------------------------------------------------------ #

    name = fields.Char(
        string='Reference',
        required=True,
        copy=False,
        readonly=True,
        default='New',
        tracking=True,
    )
    employee_id = fields.Many2one(
        comodel_name='res.users',
        string='Employee',
        required=True,
        default=lambda self: self.env.user,
        domain=[('expense_role', 'in', ['employee', 'manager', 'admin'])],
        tracking=True,
    )
    date = fields.Date(
        string='Expense Date',
        required=True,
        default=fields.Date.today,
        tracking=True,
    )
    category_id = fields.Many2one(
        comodel_name='expense.category',
        string='Category',
        required=True,
        tracking=True,
    )
    description = fields.Text(string='Description / Purpose')
    company_id = fields.Many2one(
        comodel_name='res.company',
        string='Company',
        required=True,
        default=lambda self: self.env.company,
    )

    # ------------------------------------------------------------------ #
    #  Amount & Currency                                                  #
    # ------------------------------------------------------------------ #

    currency_id = fields.Many2one(
        comodel_name='res.currency',
        string='Currency',
        required=True,
        default=lambda self: self.env.company.currency_id,
    )
    amount = fields.Monetary(
        string='Amount',
        currency_field='currency_id',
        required=True,
        tracking=True,
    )
    company_currency_id = fields.Many2one(
        comodel_name='res.currency',
        related='company_id.currency_id',
        string='Company Currency',
        readonly=True,
        store=True,
    )
    exchange_rate = fields.Float(
        string='Exchange Rate',
        digits=(16, 6),
        readonly=True,
        help='Rate used to convert submitted currency to company currency.',
    )
    amount_company_currency = fields.Monetary(
        string='Amount (Company Currency)',
        currency_field='company_currency_id',
        compute='_compute_company_currency_amount',
        store=True,
        readonly=True,
        tracking=True,
    )

    # ------------------------------------------------------------------ #
    #  Receipt                                                            #
    # ------------------------------------------------------------------ #

    receipt_image = fields.Binary(string='Receipt / Invoice Image', attachment=True)
    receipt_filename = fields.Char(string='Receipt Filename')

    # ------------------------------------------------------------------ #
    #  Workflow State                                                     #
    # ------------------------------------------------------------------ #

    state = fields.Selection(
        selection=EXPENSE_STATES,
        string='Status',
        default='draft',
        required=True,
        tracking=True,
        index=True,
    )
    rejection_reason = fields.Text(string='Rejection Reason', readonly=True)
    current_approver_id = fields.Many2one(
        comodel_name='res.users',
        string='Current Approver',
        compute='_compute_current_approver',
        store=True,
    )

    # ------------------------------------------------------------------ #
    #  Approval Lines (instance-level tracking)                          #
    # ------------------------------------------------------------------ #

    approval_line_ids = fields.One2many(
        comodel_name='expense.claim.approval.line',
        inverse_name='claim_id',
        string='Approval Steps',
        readonly=True,
    )

    # Computed approval statistics
    total_approver_count = fields.Integer(
        string='Total Approvers',
        compute='_compute_approval_stats',
        store=True,
    )
    approved_count = fields.Integer(
        string='Approved Steps',
        compute='_compute_approval_stats',
        store=True,
    )
    rejected_count = fields.Integer(
        string='Rejected Steps',
        compute='_compute_approval_stats',
        store=True,
    )
    approval_percentage = fields.Float(
        string='Approval %',
        compute='_compute_approval_stats',
        store=True,
    )

    # ------------------------------------------------------------------ #
    #  Computed Fields                                                    #
    # ------------------------------------------------------------------ #

    @api.depends('amount', 'currency_id', 'company_id')
    def _compute_company_currency_amount(self):
        for rec in self:
            if not rec.currency_id or not rec.company_currency_id:
                rec.amount_company_currency = rec.amount
                rec.exchange_rate = 1.0
                continue

            if rec.currency_id == rec.company_currency_id:
                rec.amount_company_currency = rec.amount
                rec.exchange_rate = 1.0
            else:
                rate = rec._fetch_exchange_rate(
                    rec.currency_id.name,
                    rec.company_currency_id.name,
                )
                rec.exchange_rate = rate
                rec.amount_company_currency = rec.amount * rate

    @api.depends('approval_line_ids.state')
    def _compute_approval_stats(self):
        for rec in self:
            lines = rec.approval_line_ids
            total = len(lines)
            approved = len(lines.filtered(lambda l: l.state == 'approved'))
            rejected = len(lines.filtered(lambda l: l.state == 'rejected'))
            rec.total_approver_count = total
            rec.approved_count = approved
            rec.rejected_count = rejected
            rec.approval_percentage = (approved / total * 100) if total else 0.0

    @api.depends('approval_line_ids.state', 'approval_line_ids.sequence')
    def _compute_current_approver(self):
        for rec in self:
            pending = rec.approval_line_ids.filtered(
                lambda l: l.state == 'pending'
            ).sorted('sequence')
            rec.current_approver_id = pending[0].approver_id if pending else False

    # ------------------------------------------------------------------ #
    #  Currency: Live exchange rate from exchangerate-api.com            #
    # ------------------------------------------------------------------ #

    def _fetch_exchange_rate(self, from_currency, to_currency):
        """
        Retrieve live exchange rate from https://api.exchangerate-api.com/v4/latest/{BASE}
        Falls back to Odoo's built-in rate table if the API is unreachable.
        """
        try:
            url = f'https://api.exchangerate-api.com/v4/latest/{from_currency}'
            resp = requests.get(url, timeout=10)
            if resp.status_code == 200:
                data = resp.json()
                rate = data.get('rates', {}).get(to_currency)
                if rate:
                    _logger.info(
                        'ExpenseClaim: live exchange rate %s→%s = %s',
                        from_currency, to_currency, rate,
                    )
                    return float(rate)
        except Exception as exc:
            _logger.warning('ExpenseClaim: exchange rate API failed (%s), falling back.', exc)

        # Fallback to Odoo's currency table
        from_curr = self.env['res.currency'].search([('name', '=', from_currency)], limit=1)
        to_curr = self.env['res.currency'].search([('name', '=', to_currency)], limit=1)
        if from_curr and to_curr and from_curr.rate and to_curr.rate:
            return to_curr.rate / from_curr.rate
        return 1.0

    # ------------------------------------------------------------------ #
    #  ORM Overrides                                                      #
    # ------------------------------------------------------------------ #

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('name', 'New') == 'New':
                vals['name'] = (
                    self.env['ir.sequence'].next_by_code('expense.claim') or 'New'
                )
        return super().create(vals_list)

    def copy(self, default=None):
        default = dict(default or {})
        default['name'] = 'New'
        default['state'] = 'draft'
        default['approval_line_ids'] = []
        return super().copy(default)

    # ------------------------------------------------------------------ #
    #  Workflow Actions                                                   #
    # ------------------------------------------------------------------ #

    def action_submit(self):
        """Employee submits the expense for approval."""
        for rec in self:
            if rec.state != 'draft':
                raise UserError(_('Only draft expenses can be submitted.'))
            if rec.amount <= 0:
                raise UserError(_('Expense amount must be greater than zero.'))

            rec._build_approval_lines()
            rec.write({'state': 'submitted'})
            rec.message_post(
                body=_('Expense <b>%s</b> submitted by <b>%s</b> for ₹%.2f.')
                % (rec.name, rec.employee_id.name, rec.amount_company_currency)
            )
            rec._advance_to_next_approver()

    def action_cancel(self):
        """Employee or Admin cancels a draft/submitted expense."""
        for rec in self:
            if rec.state not in ('draft', 'submitted'):
                raise UserError(
                    _('Only Draft or Submitted expenses can be cancelled.')
                )
            rec.write({'state': 'cancelled', 'current_approver_id': False})
            rec.activity_unlink(['mail.mail_activity_data_todo'])
            rec.message_post(body=_('Expense cancelled.'))

    def action_reset_to_draft(self):
        """Admin resets a rejected/cancelled expense back to draft."""
        for rec in self:
            if rec.state not in ('rejected', 'cancelled'):
                raise UserError(
                    _('Only Rejected or Cancelled expenses can be reset to Draft.')
                )
            rec.approval_line_ids.unlink()
            rec.write({
                'state': 'draft',
                'rejection_reason': False,
                'current_approver_id': False,
            })
            rec.message_post(body=_('Expense reset to Draft.'))

    def action_admin_override(self):
        """Admin instantly approves the expense, bypassing the remaining sequence."""
        for rec in self:
            if rec.state not in ('submitted', 'under_approval'):
                raise UserError(_('Only submitted or pending expenses can be overridden by Admin.'))
            
            # Mark all remaining pending lines as skipped
            rec.approval_line_ids.filtered(
                lambda l: l.state == 'pending'
            ).write({
                'state': 'skipped',
                'comment': _('Force Approved by Administrator'),
                'date_action': fields.Datetime.now(),
                'acted_by_id': self.env.uid,
            })
            
            rec.write({
                'state': 'approved',
                'current_approver_id': False,
                'rejection_reason': False,
            })
            # Clear pending to-do activities for approvers
            rec.activity_unlink(['mail.mail_activity_data_todo'])
            rec.message_post(
                body=_('⚡ <b>Admin Override:</b> Expense forced to Approved by <b>%s</b>.') % self.env.user.name
            )

    def action_approve(self):
        """Open the approve/reject wizard for the current approver."""
        self.ensure_one()
        self._check_current_user_can_act()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Approve / Reject Expense'),
            'res_model': 'expense.action.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_claim_id': self.id,
                'default_action': 'approve',
            },
        }

    def action_reject(self):
        """Open the approve/reject wizard for the current approver."""
        self.ensure_one()
        self._check_current_user_can_act()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Reject Expense'),
            'res_model': 'expense.action.wizard',
            'view_mode': 'form',
            'target': 'new',
            'context': {
                'default_claim_id': self.id,
                'default_action': 'reject',
            },
        }

    # ------------------------------------------------------------------ #
    #  Internal Approval Engine                                           #
    # ------------------------------------------------------------------ #

    def _build_approval_lines(self):
        """
        Construct expense-specific approval line records from:
          1. The employee's direct manager (if is_manager_approver is True) — inserted first.
          2. The company's active approval configuration sequence.
        """
        self.ensure_one()
        # Clean stale lines
        self.approval_line_ids.sudo().unlink()

        sequence = 10
        lines_to_create = []
        already_added_ids = set()

        # Step 1: Manager-first rule
        mgr = self.employee_id.expense_manager_id
        if mgr and mgr.is_manager_approver and mgr.id not in already_added_ids:
            lines_to_create.append({
                'claim_id': self.id,
                'sequence': sequence,
                'approver_id': mgr.id,
                'role_label': _('Manager'),
                'state': 'pending',
            })
            already_added_ids.add(mgr.id)
            sequence += 10

        # Step 2: Company approval config sequence
        config = self.env['expense.approval.config'].search(
            [('company_id', '=', self.company_id.id), ('active', '=', True)],
            limit=1,
        )
        if config:
            for line in config.approver_line_ids.sorted('sequence'):
                if line.approver_id.id not in already_added_ids:
                    lines_to_create.append({
                        'claim_id': self.id,
                        'sequence': sequence,
                        'approver_id': line.approver_id.id,
                        'role_label': line.role_label or line.approver_id.name,
                        'state': 'pending',
                    })
                    already_added_ids.add(line.approver_id.id)
                    sequence += 10

        if not lines_to_create:
            raise UserError(
                _('No approvers are configured for this company. '
                  'Please ask your administrator to set up an Approval Configuration.')
            )

        self.env['expense.claim.approval.line'].create(lines_to_create)

    def _advance_to_next_approver(self):
        """
        Move the expense to the next pending approver.
        If no more pending approvers exist, finalize approval.
        """
        self.ensure_one()
        pending = self.approval_line_ids.filtered(
            lambda l: l.state == 'pending'
        ).sorted('sequence')

        if not pending:
            # All steps done — fully approved
            self.write({'state': 'approved', 'current_approver_id': False})
            self.message_post(
                body=_('🎉 Expense <b>%s</b> fully approved!') % self.name
            )
            return

        next_line = pending[0]
        self.write({
            'state': 'under_approval',
            'current_approver_id': next_line.approver_id.id,
        })

        # Create an activity in the approver's inbox
        self.activity_schedule(
            'mail.mail_activity_data_todo',
            user_id=next_line.approver_id.id,
            note=_(
                'Please review expense <b>%s</b> submitted by <b>%s</b> '
                'for <b>%s %.2f</b> (%s).'
            ) % (
                self.name,
                self.employee_id.name,
                self.currency_id.name,
                self.amount,
                self.category_id.name,
            ),
        )

        self.message_post(
            body=_(
                '📋 Awaiting approval from <b>%s</b> (%s) — Step %d.'
            ) % (next_line.approver_id.name, next_line.role_label, next_line.sequence // 10)
        )

    def _do_approve(self, comment=''):
        """Internal: record approval for the current user's pending line."""
        self.ensure_one()
        line = self._get_current_user_pending_line()
        line.write({
            'state': 'approved',
            'comment': comment,
            'date_action': fields.Datetime.now(),
            'acted_by_id': self.env.uid,
        })
        self.activity_feedback(
            ['mail.mail_activity_data_todo'],
            user_id=self.env.uid,
            feedback=comment or _('Approved'),
        )
        self.message_post(
            body=_('✅ Approved by <b>%s</b> (%s).%s')
            % (self.env.user.name, line.role_label, f'<br/>Comment: {comment}' if comment else '')
        )

        # Check if any conditional rule now triggers full approval
        if self._evaluate_conditional_rules():
            # Mark remaining pending lines as obsolete
            self.approval_line_ids.filtered(
                lambda l: l.state == 'pending'
            ).write({'state': 'skipped'})
            self.write({'state': 'approved', 'current_approver_id': False})
            self.message_post(
                body=_('🎉 Expense auto-approved via conditional rule!')
            )
            return

        self._advance_to_next_approver()

    def _do_reject(self, reason=''):
        """Internal: record rejection for the current user's pending line."""
        self.ensure_one()
        line = self._get_current_user_pending_line()
        line.write({
            'state': 'rejected',
            'comment': reason,
            'date_action': fields.Datetime.now(),
            'acted_by_id': self.env.uid,
        })
        self.activity_feedback(
            ['mail.mail_activity_data_todo'],
            user_id=self.env.uid,
            feedback=reason or _('Rejected'),
        )
        # Mark all remaining pending as cancelled
        self.approval_line_ids.filtered(
            lambda l: l.state == 'pending'
        ).write({'state': 'cancelled'})
        self.write({
            'state': 'rejected',
            'rejection_reason': reason,
            'current_approver_id': False,
        })
        self.message_post(
            body=_('❌ Rejected by <b>%s</b> (%s).%s')
            % (self.env.user.name, line.role_label, f'<br/>Reason: {reason}' if reason else '')
        )

    def _evaluate_conditional_rules(self):
        """
        Evaluate all active conditional rules for this expense's company config.
        Returns True if ANY rule is satisfied (triggering immediate full approval).
        """
        self.ensure_one()
        config = self.env['expense.approval.config'].search(
            [('company_id', '=', self.company_id.id), ('active', '=', True)],
            limit=1,
        )
        if not config:
            return False

        for rule in config.rule_ids.filtered('active').sorted('sequence'):
            if rule.evaluate(self):
                _logger.info(
                    'ExpenseClaim %s: conditional rule "%s" triggered full approval.',
                    self.name, rule.name,
                )
                return True
        return False

    def _get_current_user_pending_line(self):
        """Return the pending approval line for the current user, or raise."""
        self.ensure_one()
        line = self.approval_line_ids.filtered(
            lambda l: l.approver_id.id == self.env.uid and l.state == 'pending'
        )
        if not line:
            raise UserError(
                _('You are not the current approver for this expense, '
                  'or you have already acted on it.')
            )
        return line[0]

    def _check_current_user_can_act(self):
        """Raise if current user cannot approve/reject this expense."""
        self.ensure_one()
        if self.state != 'under_approval':
            raise UserError(_('This expense is not currently awaiting your approval.'))

        is_admin = self.env.user.expense_role == 'admin'
        is_current_approver = self.env.uid == self.current_approver_id.id
        if not is_admin and not is_current_approver:
            raise UserError(
                _('You are not the designated approver for this step. '
                  'The current approver is %s.') % self.current_approver_id.name
            )

    # ------------------------------------------------------------------ #
    #  Constraints                                                        #
    # ------------------------------------------------------------------ #

    @api.constrains('amount')
    def _check_amount_positive(self):
        for rec in self:
            if rec.amount <= 0:
                raise ValidationError(_('Expense amount must be greater than zero.'))

    @api.constrains('date')
    def _check_date_not_future(self):
        today = fields.Date.today()
        for rec in self:
            if rec.date and rec.date > today:
                raise ValidationError(
                    _('Expense date cannot be in the future. Got: %s') % rec.date
                )
