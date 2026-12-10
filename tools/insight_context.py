"""Builds the facts the analyst LLM needs for deep insights.

The old prompt only got category totals, so the model could do little more than
restate them. This module computes, in code, the comparisons an analyst would
make: each category against its recent average, the top merchants, new merchants,
the largest single charges and recurring charges that changed or went missing.
The LLM explains and prioritises these facts; it does not calculate them.

All amounts follow the ledger convention (negative = money out). Spending is
reported as a positive number with refunds netted, via tools.month_totals.
"""
import os

import pandas as pd

from tools.month_totals import split_month, net_spending_by

LEDGER_FILE = "data/processed/historical_ledger.csv"
BASELINE_MONTHS = 3
# A category change is "notable" only if it is both large in percent and in shekels.
NOTABLE_PCT = 25.0
NOTABLE_ILS = 300.0


def load_ledger(path: str = LEDGER_FILE) -> pd.DataFrame:
    if not os.path.exists(path):
        return pd.DataFrame()
    df = pd.read_csv(path)
    df['Date'] = pd.to_datetime(df.get('Date'), errors='coerce')
    df['Amount'] = pd.to_numeric(df.get('Amount'), errors='coerce')
    return df


def _with_period(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df['Date'] = pd.to_datetime(df['Date'], errors='coerce')
    df['_period'] = df['Date'].dt.to_period('M')
    return df


def _merchant(series: pd.Series) -> pd.Series:
    return series.astype(str).str.strip()


def _baseline(history: pd.DataFrame, month_year: str):
    """Spending rows of the last BASELINE_MONTHS months before month_year that have data."""
    if history.empty or 'Date' not in history.columns:
        return pd.DataFrame(), []
    hist = _with_period(history)
    current = pd.Period(month_year, 'M')
    hist = hist[hist['_period'].notna() & (hist['_period'] < current)]
    months = sorted(hist['_period'].unique())[-BASELINE_MONTHS:]
    if not months:
        return pd.DataFrame(), []
    _, spending, _ = split_month(hist[hist['_period'].isin(months)])
    return spending, [str(m) for m in months]


def build_insight_context(current_df: pd.DataFrame, history_df: pd.DataFrame, month_year: str) -> dict:
    """Return the computed facts for one month. Pure: no I/O."""
    _, spending, _ = split_month(current_df)
    spending = spending.copy()
    spending['Merchant'] = _merchant(spending['Description'])
    total = float(-spending['Amount'].sum())

    ctx = {
        'month': month_year,
        'transaction_count': int((spending['Amount'] < 0).sum()),
        'category_vs_baseline': [],
        'top_merchants': [],
        'new_merchants': [],
        'largest_charges': [],
        'recurring_changes': [],
        'by_owner': {},
        'baseline_months': [],
    }

    # Largest single charges
    charges = spending[spending['Amount'] < 0].sort_values('Amount').head(7)
    ctx['largest_charges'] = [
        {'merchant': r.Merchant, 'amount': round(-r.Amount, 2),
         'category': r.Category, 'date': str(pd.to_datetime(r.Date, errors='coerce').date())
         if pd.notna(pd.to_datetime(r.Date, errors='coerce')) else ''}
        for r in charges.itertuples()
    ]

    # Top merchants (net, with visit count)
    merch = spending.groupby('Merchant').agg(net=('Amount', lambda s: -s.sum()), visits=('Amount', 'size'))
    merch = merch[merch['net'] > 0].sort_values('net', ascending=False).head(12)
    ctx['top_merchants'] = [
        {'merchant': m, 'amount': round(r.net, 2), 'visits': int(r.visits),
         'share_pct': round(r.net / total * 100, 1) if total > 0 else 0.0}
        for m, r in merch.iterrows()
    ]

    if 'Owner' in spending.columns:
        owners = net_spending_by(spending, 'Owner')
        ctx['by_owner'] = {str(k): round(float(v), 2) for k, v in owners.items() if v > 0}

    base, months = _baseline(history_df, month_year) if month_year else (pd.DataFrame(), [])
    ctx['baseline_months'] = months
    if base.empty:
        return ctx
    base = base.copy()
    base['Merchant'] = _merchant(base['Description'])
    n = len(months)

    # Category vs baseline average
    cur_cat = net_spending_by(spending, 'Category')
    base_cat = net_spending_by(base, 'Category') / n
    rows = []
    for cat in sorted(set(cur_cat.index) | set(base_cat.index)):
        cur = float(cur_cat.get(cat, 0.0))
        avg = float(base_cat.get(cat, 0.0))
        diff = cur - avg
        pct = (diff / avg * 100) if avg > 0 else None
        notable = abs(diff) >= NOTABLE_ILS and (pct is None or abs(pct) >= NOTABLE_PCT)
        rows.append({'category': cat, 'current': round(cur, 2), 'baseline_avg': round(avg, 2),
                     'diff': round(diff, 2), 'pct': None if pct is None else round(pct, 1),
                     'notable': notable})
    ctx['category_vs_baseline'] = sorted(rows, key=lambda r: abs(r['diff']), reverse=True)

    # New merchants: never seen in the baseline window
    known = set(base['Merchant'])
    all_cur = spending.groupby('Merchant')['Amount'].apply(lambda s: -s.sum())
    new_list = [(m, v) for m, v in all_cur.items() if m not in known and v >= 100]
    new_list.sort(key=lambda x: -x[1])
    ctx['new_merchants'] = [{'merchant': m, 'amount': round(float(v), 2)} for m, v in new_list[:8]]

    # Recurring charges: merchants charged in every baseline month
    base_p = _with_period(base)
    per_month = base_p[base_p['Amount'] < 0].groupby(['Merchant', '_period'])['Amount'].sum()
    counts = per_month.groupby(level=0).size()
    recurring = counts[counts >= max(2, n)].index
    changes = []
    for m in recurring:
        typical = float(-per_month.loc[m].mean())
        cur = float(all_cur.get(m, 0.0))
        if typical < 30:
            continue
        if cur == 0:
            changes.append({'merchant': m, 'typical': round(typical, 2), 'current': 0.0, 'status': 'missing'})
        # Small absolute floor so subscription price rises (₪50 → ₪70) still show.
        elif abs(cur - typical) >= max(15.0, typical * 0.15):
            changes.append({'merchant': m, 'typical': round(typical, 2), 'current': round(cur, 2),
                            'status': 'up' if cur > typical else 'down'})
    ctx['recurring_changes'] = sorted(changes, key=lambda c: -abs(c['current'] - c['typical']))[:10]
    return ctx


def format_context_he(ctx: dict) -> str:
    """Render the context as compact Hebrew text blocks for the prompt."""
    out = [f"מספר חיובים החודש: {ctx['transaction_count']}"]

    if ctx['category_vs_baseline']:
        out.append(f"\n**קטגוריות מול ממוצע {len(ctx['baseline_months'])} החודשים הקודמים "
                   f"({', '.join(ctx['baseline_months'])}):**")
        for r in ctx['category_vs_baseline']:
            pct = f"{r['pct']:+.0f}%" if r['pct'] is not None else "חדש"
            flag = " ⚑" if r['notable'] else ""
            out.append(f"- {r['category']}: ₪{r['current']:,.0f} (ממוצע ₪{r['baseline_avg']:,.0f}, "
                       f"הפרש ₪{r['diff']:+,.0f}, {pct}){flag}")
        out.append("(⚑ = שינוי מהותי: לפחות ₪300 וגם 25%)")
    else:
        out.append("\nאין היסטוריה להשוואה לפי קטגוריה.")

    if ctx['top_merchants']:
        out.append("\n**בתי עסק מובילים (נטו):**")
        for r in ctx['top_merchants']:
            out.append(f"- {r['merchant']}: ₪{r['amount']:,.0f} ({r['visits']} חיובים, {r['share_pct']}% מההוצאות)")

    if ctx['largest_charges']:
        out.append("\n**החיובים הבודדים הגדולים:**")
        for r in ctx['largest_charges']:
            out.append(f"- {r['date']} {r['merchant']} ({r['category']}): ₪{r['amount']:,.0f}")

    if ctx['new_merchants']:
        out.append("\n**בתי עסק חדשים (לא הופיעו בחודשי הבסיס):**")
        for r in ctx['new_merchants']:
            out.append(f"- {r['merchant']}: ₪{r['amount']:,.0f}")

    if ctx['recurring_changes']:
        status = {'up': 'עלה', 'down': 'ירד', 'missing': 'לא חויב החודש'}
        out.append("\n**חיובים קבועים שהשתנו:**")
        for r in ctx['recurring_changes']:
            out.append(f"- {r['merchant']}: בדרך כלל ₪{r['typical']:,.0f}, החודש ₪{r['current']:,.0f} ({status[r['status']]})")

    if len(ctx['by_owner']) > 1:
        out.append("\n**הוצאות לפי בעלים:** " + ", ".join(f"{k}: ₪{v:,.0f}" for k, v in ctx['by_owner'].items()))

    return "\n".join(out)
