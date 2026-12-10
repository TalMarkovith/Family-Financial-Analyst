import pandas as pd

from tools.insight_context import build_insight_context, format_context_he


def _row(date, desc, amount, cat='Food'):
    return {'Date': date, 'Description': desc, 'Amount': amount, 'Category': cat,
            'Sub_Category': cat, 'Owner': 'Tal', 'Excluded': False}


def _history():
    rows = []
    for m in ('2026-08', '2026-09', '2026-10'):
        rows += [_row(f'{m}-05', 'SUPER', -1000), _row(f'{m}-10', 'NETFLIX', -50, 'Leisure'),
                 _row(f'{m}-12', 'GYM', -200, 'Leisure'), _row(f'{m}-01', 'SALARY', 20000, 'Income')]
    return pd.DataFrame(rows)


def _november():
    return pd.DataFrame([
        _row('2026-11-05', 'SUPER', -1600),
        _row('2026-11-10', 'NETFLIX', -70, 'Leisure'),
        _row('2026-11-15', 'NEW SHOP', -400, 'Home'),
        _row('2026-11-16', 'SUPER', 100),  # refund nets against Food
        _row('2026-11-01', 'SALARY', 20000, 'Income'),
    ])


def test_category_vs_baseline_flags_notable_change():
    ctx = build_insight_context(_november(), _history(), '2026-11')
    food = next(r for r in ctx['category_vs_baseline'] if r['category'] == 'Food')
    assert food['current'] == 1500 and food['baseline_avg'] == 1000
    assert food['pct'] == 50.0 and food['notable']
    assert ctx['baseline_months'] == ['2026-08', '2026-09', '2026-10']


def test_new_merchants_and_recurring_changes():
    ctx = build_insight_context(_november(), _history(), '2026-11')
    assert [m['merchant'] for m in ctx['new_merchants']] == ['NEW SHOP']
    status = {c['merchant']: c['status'] for c in ctx['recurring_changes']}
    assert status['GYM'] == 'missing'
    assert status['NETFLIX'] == 'up'
    assert 'SUPER' in status  # 1500 vs 1000


def test_current_month_rows_in_history_are_not_baseline():
    hist = pd.concat([_history(), _november()])
    ctx = build_insight_context(_november(), hist, '2026-11')
    assert '2026-11' not in ctx['baseline_months']


def test_no_history_still_renders():
    ctx = build_insight_context(_november(), pd.DataFrame(), '2026-11')
    text = format_context_he(ctx)
    assert 'אין היסטוריה' in text
    assert ctx['top_merchants'][0]['merchant'] == 'SUPER'
    assert ctx['top_merchants'][0]['amount'] == 1500


def test_same_payee_with_different_bank_wording_is_not_new():
    """Nov 2026: 'הו"ק לגן X לסניף 12-603' was reported as new because
    earlier months had 'הע. לגן X בסניף 12-603'."""
    hist = pd.DataFrame([_row(f'{m}-02', 'הע. לגן פפה בסניף 12-603', -4950, 'Kids_Family')
                         for m in ('2026-08', '2026-09', '2026-10')])
    cur = pd.DataFrame([_row('2026-11-29', 'הו"ק לגן פפה לסניף 12-603', -4950, 'Kids_Family')])
    ctx = build_insight_context(cur, hist, '2026-11')
    assert ctx['new_merchants'] == []
    assert ctx['recurring_changes'] == []  # same amount, same payee


def test_short_names_are_not_merged():
    from tools.insight_context import _canonical_names
    names = _canonical_names(pd.Series(['BIT']), pd.Series(['BITCOIN SHOP']))
    assert names['BIT'] == 'BIT'


def test_several_missing_charges_on_one_card_warn_of_missing_file():
    from tools.insight_context import missing_by_card
    rows = []
    for m in ('2026-08', '2026-09', '2026-10'):
        rows += [dict(_row(f'{m}-10', 'HAREL HEALTH', -168, 'Insurance'), Owner='Reut', Source='Max'),
                 dict(_row(f'{m}-19', 'GOOGLE ONE', -75, 'Leisure'), Owner='Reut', Source='Max')]
    cur = pd.DataFrame([dict(_row('2026-11-12', 'SUPER', -300), Owner='Reut', Source='Max')])
    ctx = build_insight_context(cur, pd.DataFrame(rows), '2026-11')
    assert missing_by_card(ctx) == [('Reut', 'Max', 2)]
    assert 'כנראה חסר קובץ' in format_context_he(ctx)


def test_names_merge_when_all_words_of_one_are_in_the_other():
    """Nov 2026: 'ויקטורי אינטרנט' and 'ויקטורי רשת אינטרנט' were two merchants,
    so a normal grocery month read as a ₪895 drop."""
    from tools.insight_context import _canonical_names
    names = _canonical_names(pd.Series(['ויקטורי רשת אינטרנט']), pd.Series(['ויקטורי אינטרנט']))
    assert names['ויקטורי אינטרנט'] == names['ויקטורי רשת אינטרנט']
    # one shared brand word is not enough
    names = _canonical_names(pd.Series(['סופר יודה']), pd.Series(['סופר פארם']))
    assert names['סופר יודה'] != names['סופר פארם']


def test_categories_are_hebrew_and_list_their_own_merchants():
    ctx = build_insight_context(_november(), _history(), '2026-11')
    text = format_context_he(ctx)
    assert 'Leisure' not in text.split('בתי עסק מובילים')[0]  # category lines use Hebrew labels
    home = next(r for r in ctx['category_vs_baseline'] if r['category'] == 'Home')
    assert home['drivers'] == [('NEW SHOP', 400.0)]
    food = next(r for r in ctx['category_vs_baseline'] if r['category'] == 'Food')
    assert [m for m, _ in food['drivers']] == ['SUPER']
