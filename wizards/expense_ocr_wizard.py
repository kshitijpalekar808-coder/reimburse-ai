# -*- coding: utf-8 -*-
import base64
import io
import logging
import re
from datetime import datetime

import requests

from odoo import api, fields, models, _
from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

# Patterns for parsing OCR text
_AMOUNT_PATTERNS = [
    # "Total: 1,234.56"  "Grand Total 1234.00"  "Amount: 500"
    r'(?:grand\s+total|total\s+amount|total|amount|subtotal|net\s+amount|grand\s+tot)[:\s]*'
    r'[₹$€£¥₩]?\s*([\d,]+\.?\d*)',
    # Plain currency symbol followed by number: ₹1500, $12.50
    r'[₹$€£¥₩]\s*([\d,]+\.?\d*)',
]

_DATE_PATTERNS = [
    r'\b(\d{2}[/-]\d{2}[/-]\d{4})\b',   # DD/MM/YYYY or DD-MM-YYYY
    r'\b(\d{4}[/-]\d{2}[/-]\d{2})\b',   # YYYY-MM-DD
    r'\b(\d{2}[/-]\d{2}[/-]\d{2})\b',   # DD/MM/YY
    r'\b(\d{1,2}\s+\w{3,9}\s+\d{4})\b', # 12 January 2024
]

_DATE_FORMATS = [
    '%d/%m/%Y', '%d-%m-%Y', '%Y/%m/%d', '%Y-%m-%d',
    '%d/%m/%y', '%d-%m-%y', '%d %B %Y', '%d %b %Y',
]


class ExpenseOcrWizard(models.TransientModel):
    """
    OCR Receipt Scanning Wizard.

    Uses the free OCR.Space API (https://ocr.space) to extract text from
    a receipt image and auto-populate an expense claim.

    Supported image formats: JPEG, PNG, GIF, PDF (first page), BMP, TIFF.
    """
    _name = 'expense.ocr.wizard'
    _description = 'OCR Receipt Scanner'

    claim_id = fields.Many2one(
        comodel_name='expense.claim',
        string='Expense Claim',
        required=True,
        ondelete='cascade',
    )

    receipt_image = fields.Binary(
        string='Receipt / Invoice Image',
        required=True,
        help='Upload a clear photo or scan of the receipt. '
             'Supported: JPEG, PNG, PDF, BMP, TIFF.',
    )
    receipt_filename = fields.Char(string='Filename')

    # --- Extracted fields (editable before applying) ---
    extracted_amount = fields.Float(string='Extracted Amount', digits=(16, 2))
    extracted_date = fields.Date(string='Extracted Date')
    extracted_merchant = fields.Char(string='Merchant / Vendor Name')
    extracted_description = fields.Char(string='Description')
    extracted_currency_code = fields.Char(string='Detected Currency Code', size=3)

    raw_ocr_text = fields.Text(
        string='Raw OCR Text',
        readonly=True,
        help='Full text returned by the OCR engine. Useful for debugging.',
    )
    ocr_confidence = fields.Float(
        string='OCR Confidence %',
        readonly=True,
    )
    ocr_error_message = fields.Char(
        string='OCR Status',
        readonly=True,
    )

    # ------------------------------------------------------------------ #
    #  OCR Engine                                                         #
    # ------------------------------------------------------------------ #

    def action_scan_receipt(self):
        """
        Send the uploaded image to OCR.Space API and populate extracted fields.
        Uses the free public API key ('helloworld') — no registration required.
        """
        self.ensure_one()
        if not self.receipt_image:
            raise UserError(_('Please upload a receipt image first.'))

        raw_bytes = base64.b64decode(self.receipt_image)
        ocr_text, confidence = self._call_ocr_space(raw_bytes)

        self.raw_ocr_text = ocr_text
        self.ocr_confidence = confidence

        if not ocr_text or not ocr_text.strip():
            self.ocr_error_message = _(
                'OCR returned no text. Please try a clearer image.'
            )
            return self._reload()

        # Parse the extracted text
        amount = self._parse_amount(ocr_text)
        date = self._parse_date(ocr_text)
        merchant = self._parse_merchant(ocr_text)
        description = self._parse_description(ocr_text)
        currency_code = self._parse_currency_symbol(ocr_text)

        self.write({
            'extracted_amount': amount or 0.0,
            'extracted_date': date,
            'extracted_merchant': merchant or '',
            'extracted_description': description or '',
            'extracted_currency_code': currency_code or '',
            'ocr_error_message': _('✅ OCR completed. Please verify the fields below.'),
        })
        return self._reload()

    def _call_ocr_space(self, image_bytes):
        """
        Call the OCR.Space free API.
        Returns (text: str, confidence: float).
        """
        b64 = base64.b64encode(image_bytes).decode('ascii')

        # Detect image type from magic bytes
        mime = 'image/jpeg'
        if image_bytes[:4] == b'\x89PNG':
            mime = 'image/png'
        elif image_bytes[:4] == b'%PDF':
            mime = 'application/pdf'
        elif image_bytes[:2] == b'BM':
            mime = 'image/bmp'

        payload = {
            'apikey': 'helloworld',           # free OCR.Space demo key
            'base64Image': f'data:{mime};base64,{b64}',
            'language': 'eng',
            'isOverlayRequired': 'false',
            'detectOrientation': 'true',
            'scale': 'true',
            'isTable': 'false',
            'OCREngine': '2',                  # Engine 2 is more accurate for receipts
        }
        try:
            resp = requests.post(
                'https://api.ocr.space/parse/image',
                data=payload,
                timeout=30,
            )
            resp.raise_for_status()
            result = resp.json()

            if result.get('IsErroredOnProcessing'):
                errors = result.get('ErrorMessage') or ['Unknown OCR error']
                raise UserError(_('OCR Error: %s') % errors[0])

            parsed = result.get('ParsedResults') or []
            if not parsed:
                return '', 0.0

            text = parsed[0].get('ParsedText', '')
            # OCR.Space doesn't return per-page confidence in free tier;
            # we estimate based on exit code: 0 = parsed OK
            confidence = 95.0 if result.get('OCRExitCode') == 1 else 70.0
            return text, confidence

        except requests.RequestException as exc:
            _logger.error('OCR.Space API request failed: %s', exc)
            raise UserError(
                _('Could not reach OCR service. Please check your internet connection.\n%s') % str(exc)
            )

    # ------------------------------------------------------------------ #
    #  Text Parsers                                                       #
    # ------------------------------------------------------------------ #

    def _parse_amount(self, text):
        """Extract the largest amount that looks like the total from OCR text."""
        text_lower = text.lower()
        # Try specific total-line patterns first (most reliable)
        for pattern in _AMOUNT_PATTERNS:
            matches = re.findall(pattern, text_lower, re.IGNORECASE)
            amounts = []
            for m in matches:
                try:
                    amounts.append(float(m.replace(',', '')))
                except ValueError:
                    pass
            if amounts:
                return max(amounts)  # Pick largest match (usually the grand total)
        # Fallback: all numbers ≥ 1 in the text
        all_nums = re.findall(r'\b([\d,]+\.\d{2})\b', text)
        values = []
        for n in all_nums:
            try:
                values.append(float(n.replace(',', '')))
            except ValueError:
                pass
        return max(values) if values else 0.0

    def _parse_date(self, text):
        """Extract the first recognisable date from OCR text."""
        for pattern in _DATE_PATTERNS:
            match = re.search(pattern, text, re.IGNORECASE)
            if not match:
                continue
            raw = match.group(1)
            for fmt in _DATE_FORMATS:
                try:
                    dt = datetime.strptime(raw, fmt)
                    return dt.date()
                except ValueError:
                    continue
        return None

    def _parse_merchant(self, text):
        """
        Heuristic: The merchant name is usually on the first non-empty line
        of the receipt (before any item lines or dates).
        """
        lines = [l.strip() for l in text.split('\n') if l.strip()]
        if not lines:
            return ''
        # Skip lines that look like addresses (contain digits at start) or are very short
        for line in lines[:5]:
            if len(line) >= 3 and not re.match(r'^\d', line):
                return line[:100]
        return lines[0][:100] if lines else ''

    def _parse_description(self, text):
        """
        Build a concise description from prominent lines in the receipt
        (skipping merchant/total/date lines already captured).
        """
        lines = [l.strip() for l in text.split('\n') if l.strip()]
        # Skip first (merchant) and lines that are just numbers/totals
        meaningful = []
        for line in lines[1:8]:
            if re.match(r'^[\d\s\W]+$', line):
                continue
            if len(line) >= 5:
                meaningful.append(line)
        return '; '.join(meaningful[:3])[:250] if meaningful else ''

    def _parse_currency_symbol(self, text):
        """Detect currency from symbols in the receipt text."""
        symbol_map = {
            '₹': 'INR', '$': 'USD', '€': 'EUR',
            '£': 'GBP', '¥': 'JPY', '₩': 'KRW',
        }
        for symbol, code in symbol_map.items():
            if symbol in text:
                return code

        # Check ISO codes
        iso_match = re.search(r'\b(USD|EUR|GBP|INR|JPY|AED|SGD|AUD|CAD)\b', text)
        if iso_match:
            return iso_match.group(1)
        return ''

    # ------------------------------------------------------------------ #
    #  Apply to Claim                                                     #
    # ------------------------------------------------------------------ #

    def action_apply_to_claim(self):
        """Copy extracted OCR data back to the expense claim."""
        self.ensure_one()
        if not self.claim_id:
            raise UserError(_('No expense claim linked.'))

        vals = {
            'receipt_image': self.receipt_image,
            'receipt_filename': self.receipt_filename,
        }
        if self.extracted_amount:
            vals['amount'] = self.extracted_amount
        if self.extracted_date:
            vals['date'] = self.extracted_date
        if self.extracted_merchant or self.extracted_description:
            parts = filter(None, [self.extracted_merchant, self.extracted_description])
            vals['description'] = ' — '.join(parts)
        if self.extracted_currency_code:
            currency = self.env['res.currency'].search(
                [('name', '=', self.extracted_currency_code.upper())], limit=1
            )
            if currency:
                vals['currency_id'] = currency.id

        self.claim_id.write(vals)
        self.claim_id.message_post(
            body=_('📷 Receipt scanned via OCR. Extracted: '
                   '<b>%(amount)s</b> on <b>%(date)s</b> from <b>%(merchant)s</b>.')
            % {
                'amount': self.extracted_amount,
                'date': self.extracted_date or _('unknown date'),
                'merchant': self.extracted_merchant or _('unknown merchant'),
            }
        )
        return {'type': 'ir.actions.act_window_close'}

    # ------------------------------------------------------------------ #
    #  Helpers                                                            #
    # ------------------------------------------------------------------ #

    def _reload(self):
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
        }
