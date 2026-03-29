# -*- coding: utf-8 -*-
from odoo import api, fields, models, _
from odoo.exceptions import ValidationError


class ExpenseApprovalRule(models.Model):
    """
    Conditional rules that can short-circuit (or supplement) the sequential flow.

    Rule Types:
      - percentage : If X% of the configured approvers have approved → auto-approve.
      - specific   : If a specific key approver (e.g., CFO) has approved → auto-approve,
                     regardless of what others have done.
      - hybrid     : Either the percentage threshold is reached OR the specific approver
                     has approved — whichever happens first triggers full approval.

    Amount Filtering:
      A rule only applies if the expense's company-currency amount falls within
      [min_amount, max_amount].  Leave both at 0 to apply to all amounts.
    """
    _name = 'expense.approval.rule'
    _description = 'Conditional Approval Rule'
    _order = 'sequence asc'

    config_id = fields.Many2one(
        comodel_name='expense.approval.config',
        string='Configuration',
        required=True,
        ondelete='cascade',
    )
    sequence = fields.Integer(default=10)
    name = fields.Char(string='Rule Name', required=True)
    active = fields.Boolean(default=True)

    rule_type = fields.Selection(
        selection=[
            ('percentage', 'Percentage Rule'),
            ('specific',   'Specific Approver Rule'),
            ('hybrid',     'Hybrid Rule (Percentage OR Specific Approver)'),
        ],
        string='Rule Type',
        required=True,
    )

    # --- Percentage branch ---
    required_percentage = fields.Float(
        string='Required Approval %',
        default=60.0,
        help='Minimum percentage of configured approvers who must approve '
             'for this rule to trigger.  E.g., 60 means 60% of approvers.',
    )

    # --- Specific approver branch ---
    specific_approver_id = fields.Many2one(
        comodel_name='res.users',
        string='Key Approver',
        domain=[('expense_role', 'in', ['manager', 'admin'])],
        help='Once this person approves, the expense is considered fully approved.',
    )

    # --- Amount filter ---
    min_amount = fields.Float(
        string='Min Amount (Company Currency)',
        default=0.0,
        help='Rule only applies if claim amount >= this value.  0 = no minimum.',
    )
    max_amount = fields.Float(
        string='Max Amount (Company Currency)',
        default=0.0,
        help='Rule only applies if claim amount <= this value.  0 = no maximum.',
    )

    # ------------------------------------------------------------------ #
    #  Evaluation                                                         #
    # ------------------------------------------------------------------ #

    def evaluate(self, claim):
        """
        Returns True if this rule is satisfied for the given expense.claim record.
        Called after each individual approval action.
        """
        self.ensure_one()

        # Check amount filter
        amount = claim.amount_company_currency
        if self.min_amount > 0 and amount < self.min_amount:
            return False
        if self.max_amount > 0 and amount > self.max_amount:
            return False

        approved_lines = claim.approval_line_ids.filtered(lambda l: l.state == 'approved')
        total_lines = claim.approval_line_ids

        if self.rule_type == 'percentage':
            if not total_lines:
                return False
            pct = (len(approved_lines) / len(total_lines)) * 100
            return pct >= self.required_percentage

        elif self.rule_type == 'specific':
            if not self.specific_approver_id:
                return False
            return any(l.approver_id == self.specific_approver_id for l in approved_lines)

        elif self.rule_type == 'hybrid':
            # Either condition suffices
            pct_met = False
            if total_lines:
                pct = (len(approved_lines) / len(total_lines)) * 100
                pct_met = pct >= self.required_percentage

            specific_met = (
                self.specific_approver_id and
                any(l.approver_id == self.specific_approver_id for l in approved_lines)
            )
            return pct_met or specific_met

        return False

    # ------------------------------------------------------------------ #
    #  Constraints                                                        #
    # ------------------------------------------------------------------ #

    @api.constrains('rule_type', 'required_percentage')
    def _check_percentage(self):
        for rule in self:
            if rule.rule_type in ('percentage', 'hybrid'):
                if not (0 < rule.required_percentage <= 100):
                    raise ValidationError(
                        _('Required Approval % must be between 1 and 100 (got %.1f).')
                        % rule.required_percentage
                    )

    @api.constrains('rule_type', 'specific_approver_id')
    def _check_specific_approver(self):
        for rule in self:
            if rule.rule_type in ('specific', 'hybrid') and not rule.specific_approver_id:
                raise ValidationError(
                    _('A "Specific Approver" or "Hybrid" rule must have a Key Approver set.')
                )

    @api.constrains('min_amount', 'max_amount')
    def _check_amounts(self):
        for rule in self:
            if rule.min_amount < 0 or rule.max_amount < 0:
                raise ValidationError(_('Amounts cannot be negative.'))
            if rule.min_amount and rule.max_amount and rule.min_amount > rule.max_amount:
                raise ValidationError(_('Min Amount cannot be greater than Max Amount.'))
