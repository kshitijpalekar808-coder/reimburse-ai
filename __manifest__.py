# -*- coding: utf-8 -*-
{
    'name': 'Expense Reimbursement Management',
    'version': '17.0.1.0.0',
    'category': 'Human Resources/Expenses',
    'summary': 'Smart multi-level expense reimbursement with conditional approval flows, OCR, and live multi-currency support',
    'description': """
Expense Reimbursement Management
=================================
Features:
- Auto company setup with country-based currency detection (restcountries.com)
- Role-based access: Admin / Manager / Employee
- Multi-level sequential approvals with custom sequence (Manager → Finance → Director)
- Manager-first enforcement via IS_MANAGER_APPROVER flag
- Conditional approval rules: Percentage, Specific Approver, Hybrid
- OCR receipt scanning via OCR.Space API (auto-extract amount, date, merchant)
- Live currency conversion via exchangerate-api.com
- Full chatter/activity trail on every expense
    """,
    'author': 'Hackathon Team',
    'depends': ['base', 'mail', 'hr', 'web'],
    'data': [
        'security/security_groups.xml',
        'security/ir.model.access.csv',
        'data/sequences.xml',
        'data/expense_categories.xml',
        'views/res_users_views.xml',
        'views/expense_claim_views.xml',
        'views/approval_config_views.xml',
        'views/approval_rule_views.xml',
        'views/expense_ocr_views.xml',
        'views/menus.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'expense_reimbursement/static/src/css/expense.css',
        ],
    },
    'post_init_hook': 'post_init_hook',
    'installable': True,
    'application': True,
    'auto_install': False,
    'license': 'LGPL-3',
    'images': ['static/description/icon.png'],
}
