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
