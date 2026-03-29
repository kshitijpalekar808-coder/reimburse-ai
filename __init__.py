# -*- coding: utf-8 -*-
from . import models
from . import wizards


def post_init_hook(env):
    """
    On first install: detect the server locale's country and set the
    company currency accordingly using restcountries.com API.
    Also ensures the installing user is given the Admin expense role.
    """
    import requests
    import locale

    company = env.company

    # Try to detect country from locale (e.g., en_IN → India)
    try:
        lang_code = locale.getdefaultlocale()[0] or ''
        if '_' in lang_code:
            country_code = lang_code.split('_')[1].upper()
            country = env['res.country'].search([('code', '=', country_code)], limit=1)
            if country and not company.country_id:
                company.country_id = country

        # Fetch currencies for the company country using restcountries.com
        if company.country_id:
            resp = requests.get(
                'https://restcountries.com/v3.1/alpha/' + company.country_id.code,
                params={'fields': 'currencies'},
                timeout=10,
            )
            if resp.status_code == 200:
                data = resp.json()
                currencies = data.get('currencies', {})
                if currencies:
                    currency_code = list(currencies.keys())[0]
                    currency = env['res.currency'].search([('name', '=', currency_code)], limit=1)
                    if currency and not currency.active:
                        currency.active = True
                    if currency:
                        company.currency_id = currency
    except Exception:
        pass  # Non-fatal — keep existing currency

    # Give the installing user the Admin expense role
    admin_user = env.user
    if admin_user:
        admin_user.expense_role = 'admin'
