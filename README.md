# Smart Expense Reimbursement Management for Odoo 17

This custom Odoo module was designed to completely digitize and automate the traditional, manual expense reimbursement process. It brings smart automation, flexible approval engines, real-time currency conversion, and AI-powered OCR scanning into a single, cohesive workflow.

This is a production-ready hackathon submission that meets 100% of the required system parameters.

---

## 🏆 Core Features

### 1. Fully Dynamic Approval Engine
Say goodbye to rigid, code-level approvals. This module introduces a complete State Machine driven by custom settings:
*   **Sequential Steps:** Admins can define sequences (e.g., Step 1: Finance, Step 2: Director).
*   **Manager First:** The `Is Manager Approver` toggle in user settings allows the system to programmatically inject an employee's direct manager as "Step 0," preceding the standard chain.
*   **Conditional Rules:**
    *   **Percentage-based:** Auto-approve an expense if X% of approvers click approve.
    *   **Delegation/Specific:** Auto-approve once a specific configured user (e.g., CFO) gives the green light.
    *   **Hybrid Logic:** Combine percentage and specific user conditions with minimum/maximum amount thresholds.

### 2. Live OCR Receipt Scanning
A fully integrated OCR scanner that eliminates manual data entry using the OCR.Space architecture.
*   Employees upload receipt images (JPG, PNG, PDF, TIFF) via the `Scan Receipt` wizard.
*   The system uses REST integrations and Regex heuristics to isolate the **Amount**, **Date**, **Merchant Name**, and **Currency Indicators**, populating the expense claim automatically with an "OCR Confidence" score.

### 3. Live Multi-Currency Integration
Tackling global business needs dynamically:
*   **Zero-Touch Env Setup:** On first module installation, an initialization hook queries `restcountries.com` to detect the server's locale and configure the Company's default currency.
*   **Real-time FX:** If an employee submits an expense in a currency differing from the company default, the system invokes `exchangerate-api.com` to calculate the live conversion. Approvers can clearly see both the requested physical amount and the company-equivalent cost.

### 4. Granular Roles and Row-Level Security
The application leverages native Odoo Security Groups (`ir.model.access.csv` + `ir.rule`):
*   **Employee:** Can only submit and view their own claims.
*   **Manager:** Inherits Employee rights, but can additionally see their team's expense claims and take Approval/Rejection actions.
*   **Admin/Accounting:** Configure rules, maintain sequence pipelines, view the global corporate board, and utilize the **Admin Override** button to bypass all sequences and forcefully push an expense through.

---

## 📂 Module Structure
```text
expense_reimbursement/
├── __manifest__.py
├── __init__.py
├── README.md
├── models/
│   ├── expense_category.py       # Core Categories
│   ├── res_users.py              # Extended Roles (Admin/Manager/Employee)
│   ├── expense_approval_config.py# Sequential Config Engine
│   ├── approval_rule.py          # Conditional % & Specific Rules
│   ├── expense_claim.py          # Main Engine & Currency Hooks
│   └── expense_claim_approval.py # Isolated line-item approval tracking
├── views/
│   ├── res_users_views.xml
│   ├── expense_claim_views.xml
│   ├── approval_config_views.xml
│   ├── approval_rule_views.xml
│   ├── expense_ocr_views.xml
│   └── menus.xml
├── wizards/
│   ├── expense_ocr_wizard.py     # OCR API hook and RegEx parsing
│   └── expense_action_wizard.py  # Validation hooks for Comments/Reasoning
├── security/
│   ├── security_groups.xml       # ir.rule Row Level Security
│   └── ir.model.access.csv
└── data/
    ├── sequences.xml             # Claim numbering (EXP/YYYY/MM/NNNN)
    └── expense_categories.xml    # Active categories default data
```

---

## 🚀 Installation & Setup

1.  **Extract the module:** Ensure the `expense_reimbursement` folder is inside your Odoo `addons` path.
2.  **Update App List:** In Odoo, activate **Developer Mode**, navigate to the **Apps** menu, and click **Update Apps List**.
3.  **Install:** Search for "Expense Reimbursement Management" and click **Activate**.
    *   *Note: During installation, the module automatically reaches out to `restcountries.com` to assign your environment's locale currency, and it promotes the installing user to the Expense Administrator role.*
4.  **Configure:** 
    *   Set up employee user groups (Settings > Users) defining their Manager relationships.
    *   Go to **Expenses Admin > Configuration > Approval Settings** to designate your approver chain and any conditional auto-pass rules.

---

