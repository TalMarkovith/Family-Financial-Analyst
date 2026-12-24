# pages/2_💼_Investments.py
"""
Investments — the family's long-term savings and brokerage account.

The data lives in a separate project (tal-reut-investment), which owns it and
builds `portfolio_summary.json` from its own source file. This page only reads
that summary, and never stores account or ID numbers. It can change two things in
that project, and only from this computer: a product's fees and tracks (edit tab,
tools/investments_editor.py) and the action items (tools/action_items.py).

Location: env var INVESTMENTS_SUMMARY_PATH, else the default path below.
"""
import json
import logging
import os
from pathlib import Path

import pandas as pd
import plotly.express as px
import streamlit as st

from tools.action_items import KINDS, STATUSES, agent_message, items_path, load_items, save_items
from tools.investments_editor import EXPOSURES, EditError, load_source, save_product, source_path, track_rows

DEFAULT_PATH = Path.home() / "projects" / "tal-reut-investment" / "03_ניתוח" / "portfolio_summary.json"
REQUIRED_KEYS = {"schema", "as_of", "rows", "by_cat", "by_prov", "by_owner", "total", "exposure", "holdings", "insurance"}
log = logging.getLogger("investments_page")

st.set_page_config(page_title="Investments", page_icon="💼", layout="wide")
if "lang" not in st.session_state:
    st.session_state.lang = "he"
L = st.session_state.lang
_dir = "rtl" if L == "he" else "ltr"

T = {
    "he": {
        "title": "💼 השקעות וחסכונות", "subtitle": "פנסיה, גמל, השתלמות ותיק מסחר",
        "missing": "לא נמצא קובץ נתוני ההשקעות. הריצו `python3 scripts/build_all.py` בפרויקט tal-reut-investment.",
        "invalid": "קובץ נתוני ההשקעות לא תקין. בנו אותו מחדש עם scripts/build_all.py.",
        "stale": "נתוני פנסיה/גמל/השתלמות נכונים ל־{inst}; תיק המסחר נכון ל־{trd}.",
        "k_total": "סך הנכסים", "k_fee": "דמי ניהול בשנה (הערכה)", "k_dep": "הפקדות חודשיות",
        "k_ins": "פרמיות ביטוח בחודש (ידוע)",
        "group": "קיבוץ", "g_cat": "סוג מוצר", "g_prov": "גוף מנהל", "g_owner": "בעלים",
        "where": "איפה הכסף נמצא", "fees": "דמי ניהול בשנה", "exposure": "חשיפה לפי סוג נכס (בקירוב)",
        "t_sum": "📊 סיכום", "t_trade": "📈 תיק מסחר", "t_rows": "🗂️ לפי סוג מוצר", "t_ins": "🛡️ ביטוחים",
        "name": "שם", "balance": "יתרה", "share": "% מהנכסים", "deposit": "הפקדה חודשית",
        "fee": "₪ בשנה", "rate": "% מהיתרה", "count": "מוצרים",
        "r_title": "תשואות לפי אקסלנס (נכון ל־{as_of})", "r_month": "תשואה חודשית", "r_year": "תשואה שנתית",
        "r_trailing_12m": "12 חודשים אחרונים", "r_since_inception": "תשואה מצטברת",
        "r_note": "התשואות כפי שאקסלנס מציגה אותן, בניטרול הפקדות ומשיכות. "
                  "העמודה 'רווח לא ממומש (%)' בטבלה היא רווח על עלות FIFO, ולא תשואה.",
        "h_name": "נייר", "h_region": "אזור", "h_qty": "כמות", "h_cost": "עלות FIFO",
        "h_pnl": "רווח/הפסד לא ממומש", "h_value": "שווי", "h_unrealized": "רווח לא ממומש (%)", "h_weight": "משקל",
        "all": "הכול", "p_product": "מוצר", "p_provider": "גוף", "p_acc": "ד״נ מצבירה", "p_dep": "ד״נ מהפקדה",
        "p_src": "מקור ד״נ", "p_tracks": "מסלולים", "p_target": "מסלולי יעד", "p_as_of": "נכון ל",
        "unknown": "לא ידוע", "no_split": "אין עדיין חלוקה בפועל", "per_year": "דמי ניהול בשנה",
        "of_assets": "מהנכסים", "per_month": "בחודש (ידוע)", "i_cover": "כיסוי", "i_insured": "מבוטחים",
        "i_channel": "ערוץ", "i_amount": "היקף", "i_monthly": "פרמיה חודשית", "i_status": "הערה",
        "i_start": "התחלה", "i_end": "סיום", "other": "אחר",
        "managed": "כמה כסף מנוהל בכל גוף", "total": "סה״כ",
        "funds": "אילו כספים להציג", "f_all": "הכול", "f_nopension": "בלי פנסיה", "f_liquid": "רק נזיל",
        "share_shown": "% מהסכום המוצג", "n_all": "כל הכספים, כולל פנסיה.",
        "n_nopension": "בלי פנסיה. כולל קרנות השתלמות וגמל שעוד לא נזילות.",
        "n_liquid": "רק כסף שאפשר למשוך היום, כולל החיסכון על שם ארבל. גמל להשקעה ותיק המסחר נזילים, "
                    "אבל במשיכה משלמים מס על הרווח.",
        "t_edit": "✏️ עריכה", "e_pick": "מוצר לעריכה", "e_acc": "דמי ניהול מצבירה (%)",
        "e_dep": "דמי ניהול מהפקדה (%)", "e_src": "מקור דמי הניהול", "e_tsrc": "מקור המסלולים",
        "e_tracks": "מסלולים בפועל", "e_name": "שם המסלול", "e_pct": "אחוז", "e_exp": "סוג נכס",
        "e_help": "כותבים 0.39 בשביל 0.39%. אפשר להוסיף שורות בטבלה ולמחוק אותן. אם המסלולים מסתכמים בפחות "
                  "מ־100%, היתרה תסומן כחסרה. בלי מספרי חשבון, פוליסה או ת.ז.",
        "e_save": "שמירה", "e_saved": "נשמר, והדשבורד והאקסל נבנו מחדש.", "e_same": "לא היה מה לשמור: לא השתנה כלום.",
        "e_local": "עריכה אפשרית רק מהמחשב שמריץ את האפליקציה.",
        "e_source": "לא הצלחתי לקרוא את קובץ הנתונים portfolio_data.json.",
        "e_conflict": "קובץ הנתונים השתנה מאז שהעמוד נטען. רעננו ונסו שוב.",
        "e_fee": "דמי ניהול צריכים להיות בין 0 ל־10 אחוזים.", "e_text": "הטקסט ארוך מדי (עד 120 תווים).",
        "e_track_name": "יש מסלול בלי שם.", "e_track_pct": "לכל מסלול צריך אחוז בין 0.01 ל־100.",
        "e_track_dup": "אותו מסלול מופיע פעמיים.", "e_track_sum": "המסלולים מסתכמים ביותר מ־100%",
        "e_exposure": "סוג נכס לא מוכר", "e_write": "השמירה לקובץ נכשלה.",
        "e_build": "בניית הדשבורד נכשלה, ולכן השינוי בוטל והנתונים הקודמים הוחזרו.",
        "t_act": "✅ משימות לארז", "a_open": "פתוחות", "a_urgent": "מתוכן דחופות", "a_sent": "מחכות לתשובה",
        "a_done": "נסגרו", "a_col_text": "מה לשאול או לזכור", "a_col_topic": "נושא", "a_col_kind": "סוג",
        "a_col_status": "סטטוס", "a_col_urgent": "דחוף", "a_col_due": "תאריך יעד", "a_col_answer": "תשובה / הערה",
        "k_question": "שאלה לארז", "k_reminder": "תזכורת לארז", "k_mine": "משימה שלי",
        "s_open": "פתוח", "s_sent": "נשלח", "s_done": "נסגר",
        "a_help": "לחיצה כפולה על תא מציגה את הטקסט המלא ופותחת אותו לעריכה. אפשר להוסיף שורה בתחתית הטבלה ולמחוק שורות. השינויים נשמרים רק אחרי לחיצה על שמירה. "
                  "בלי מספרי חשבון, פוליסה, ת.ז. או טלפון.",
        "a_saved": "המשימות נשמרו.", "a_msg": "הודעה מוכנה לארז", "a_none": "אין כרגע שאלות או תזכורות פתוחות לארז.",
        "a_msg_note": "כל השאלות והתזכורות בסטטוס 'פתוח', לפי מה שנשמר. אחרי ששולחים, משנים את הסטטוס ל'נשלח'.",
        "a_greet": "היי ארז, כמה דברים להשלמה:", "a_h_question": "שאלות:", "a_h_reminder": "תזכורות:",
        "a_bye": "אשמח לקבל מסמכים בלי ת.ז. ומספרי חשבון ופוליסה. תודה!",
        "a_source": "לא הצלחתי לקרוא את קובץ המשימות action_items.json.", "a_text": "יש שורה בלי טקסט.",
        "a_long": "הטקסט ארוך מדי:", "a_choice": "סוג או סטטוס לא מוכרים.", "a_due": "תאריך היעד לא תקין.",
        "a_number": "יש מספר ארוך שנראה כמו מספר חשבון, פוליסה, ת.ז. או טלפון. מחקו אותו. סכומים כותבים עם פסיקים.",
    },
    "en": {
        "title": "💼 Investments & Savings", "subtitle": "Pension, provident, study funds and brokerage",
        "missing": "Investments data file not found. Run `python3 scripts/build_all.py` in tal-reut-investment.",
        "invalid": "Investments data file is invalid. Rebuild it with scripts/build_all.py.",
        "stale": "Pension/provident data as of {inst}; brokerage as of {trd}.",
        "k_total": "Total assets", "k_fee": "Annual fees (est.)", "k_dep": "Monthly deposits",
        "k_ins": "Monthly insurance (known)",
        "group": "Group by", "g_cat": "Product type", "g_prov": "Provider", "g_owner": "Owner",
        "where": "Where the money is", "fees": "Annual fees", "exposure": "Exposure by asset (approx.)",
        "t_sum": "📊 Summary", "t_trade": "📈 Brokerage", "t_rows": "🗂️ By product type", "t_ins": "🛡️ Insurance",
        "name": "Name", "balance": "Balance", "share": "% of assets", "deposit": "Monthly deposit",
        "fee": "₪ / year", "rate": "% of balance", "count": "Products",
        "r_title": "Returns per Excellence (as of {as_of})", "r_month": "Monthly", "r_year": "Year to date",
        "r_trailing_12m": "Last 12 months", "r_since_inception": "Cumulative",
        "r_note": "Returns as Excellence reports them, net of deposits and withdrawals. "
                  "The 'Unrealized gain (%)' column is gain on FIFO cost, not a return.",
        "h_name": "Security", "h_region": "Region", "h_qty": "Qty", "h_cost": "FIFO cost",
        "h_pnl": "Unrealized P&L", "h_value": "Value", "h_unrealized": "Unrealized gain (%)", "h_weight": "Weight",
        "all": "All", "p_product": "Product", "p_provider": "Provider", "p_acc": "Fee on balance",
        "p_dep": "Fee on deposit", "p_src": "Fee source", "p_tracks": "Tracks", "p_target": "Target tracks",
        "p_as_of": "As of", "unknown": "Unknown", "no_split": "No actual split yet", "per_year": "fees per year",
        "of_assets": "of assets", "per_month": "per month (known)", "i_cover": "Cover", "i_insured": "Insured",
        "i_channel": "Channel", "i_amount": "Amount", "i_monthly": "Monthly premium", "i_status": "Note",
        "i_start": "Start", "i_end": "End", "other": "Other",
        "managed": "Money managed by each provider", "total": "Total",
        "funds": "Money to show", "f_all": "Everything", "f_nopension": "Without pension", "f_liquid": "Liquid only",
        "share_shown": "% of amount shown", "n_all": "All money, pension included.",
        "n_nopension": "Without pension. Includes study and provident funds that are still locked.",
        "n_liquid": "Only money that can be withdrawn today, including Arbel's savings. Investment provident funds "
                    "and brokerage are liquid, but gains are taxed on withdrawal.",
        "t_edit": "✏️ Edit", "e_pick": "Product to edit", "e_acc": "Fee on balance (%)",
        "e_dep": "Fee on deposit (%)", "e_src": "Fee source", "e_tsrc": "Tracks source",
        "e_tracks": "Actual tracks", "e_name": "Track name", "e_pct": "Percent", "e_exp": "Asset type",
        "e_help": "Type 0.39 for 0.39%. Rows can be added to and deleted from the table. If tracks add up to less "
                  "than 100%, the rest is marked as missing. No account, policy or ID numbers.",
        "e_save": "Save", "e_saved": "Saved. The dashboard and workbook were rebuilt.", "e_same": "Nothing changed.",
        "e_local": "Editing is only available on the computer running the app.",
        "e_source": "Could not read portfolio_data.json.",
        "e_conflict": "The data file changed since this page loaded. Refresh and try again.",
        "e_fee": "Fees must be between 0 and 10 percent.", "e_text": "Text is too long (120 characters max).",
        "e_track_name": "A track has no name.", "e_track_pct": "Each track needs a percent from 0.01 to 100.",
        "e_track_dup": "The same track appears twice.", "e_track_sum": "Tracks add up to more than 100%",
        "e_exposure": "Unknown asset type", "e_write": "Saving the file failed.",
        "e_build": "The rebuild failed, so the change was undone and the previous data restored.",
        "t_act": "✅ Action items", "a_open": "Open", "a_urgent": "Of which urgent", "a_sent": "Awaiting answer",
        "a_done": "Closed", "a_col_text": "What to ask or remember", "a_col_topic": "Topic", "a_col_kind": "Type",
        "a_col_status": "Status", "a_col_urgent": "Urgent", "a_col_due": "Due", "a_col_answer": "Answer / note",
        "k_question": "Question for Erez", "k_reminder": "Reminder for Erez", "k_mine": "My task",
        "s_open": "Open", "s_sent": "Sent", "s_done": "Closed",
        "a_help": "Double-click a cell to see its full text and edit it. Add a row at the bottom, or delete rows. Changes are kept only after Save. "
                  "No account, policy, ID or phone numbers.",
        "a_saved": "Action items saved.", "a_msg": "Message ready for Erez", "a_none": "Nothing open for Erez right now.",
        "a_msg_note": "Every saved question and reminder with status 'Open'. After sending, set them to 'Sent'.",
        "a_greet": "Hi Erez, a few things to complete:", "a_h_question": "Questions:", "a_h_reminder": "Reminders:",
        "a_bye": "Please send documents without ID, account or policy numbers. Thanks!",
        "a_source": "Could not read action_items.json.", "a_text": "A row has no text.",
        "a_long": "Text is too long:", "a_choice": "Unknown type or status.", "a_due": "The due date is not valid.",
        "a_number": "A long number looks like an account, policy, ID or phone number. Remove it. Write amounts with commas.",
    },
}[L]

st.markdown(
    f"""<style>
    .stApp {{ background: #1f2347; }}
    .main .block-container {{ direction: {_dir}; max-width: 1300px; color: #e8e8f0; }}
    .stApp h1, .stApp h2, .stApp h3, .stApp h4 {{ color: #fff !important; }}
    .stApp [data-testid="stCaptionContainer"] p {{ color: #b8bce0 !important; }}
    .stApp [data-baseweb="tab"] p {{ color: #c5c8e6 !important; }}
    .stApp [data-baseweb="tab"][aria-selected="true"] p {{ color: #fff !important; }}
    .stApp [data-testid="stMainBlockContainer"] {{ direction: {_dir}; }}
    label, div[role="radiogroup"] label p {{ color: #d0d3ee !important; }}
    div[data-testid="stMetric"] {{ background: #262a4d; border-radius: 12px; padding: 14px 18px; border: 1px solid #34395e; }}
    div[data-testid="stMetricLabel"] p {{ color: #b8bce0 !important; }}
    div[data-testid="stMetricValue"] {{ color: #fff; }}
    .stDataFrame {{ direction: ltr; }}
    </style>""",
    unsafe_allow_html=True,
)


@st.cache_data(ttl=60)
def load_summary(path: str):
    """Read and validate the summary file. Returns (data, error_key)."""
    p = Path(path).expanduser()
    if not p.is_file():
        return None, "missing"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        log.warning("investments summary unreadable")
        return None, "invalid"
    if not isinstance(data, dict) or not REQUIRED_KEYS <= data.keys() or data.get("schema") != 1:
        log.warning("investments summary failed schema check")
        return None, "invalid"
    return data, None


path = os.environ.get("INVESTMENTS_SUMMARY_PATH", str(DEFAULT_PATH))
data, err = load_summary(path)
log.info("investments page viewed (data loaded: %s)", err is None)

st.markdown(f"## {T['title']}")
st.caption(T["subtitle"])
if err:
    st.info(T[err])
    st.stop()

st.warning(T["stale"].format(inst=data["as_of"]["institutional"], trd=data["as_of"]["trading"]))

tot = data["total"]
shek = lambda v: f"₪{v:,.0f}"
k = st.columns(4)
k[0].metric(T["k_total"], shek(tot["balance"]))
k[1].metric(T["k_fee"], shek(tot["fee"]), delta=f"{tot['rate']:.2%}", delta_color="off")
k[2].metric(T["k_dep"], shek(tot["deposit"]))
k[3].metric(T["k_ins"], shek(data["ins_total"]))

st.markdown("---")
tab_sum, tab_trade, tab_rows, tab_ins, tab_act, tab_edit = st.tabs(
    [T["t_sum"], T["t_trade"], T["t_rows"], T["t_ins"], T["t_act"], T["t_edit"]])

BAR = dict(template="plotly_dark", paper_bgcolor="rgba(0,0,0,0)", plot_bgcolor="rgba(0,0,0,0)",
           margin=dict(l=10, r=10, t=40, b=10), showlegend=False,
           font_color="#d0d3ee", title_font_color="#ffffff")


def show(df: pd.DataFrame, money=(), pct=()):
    """Display-only table: format money/percent columns as text so they read the same everywhere."""
    out = df.copy()
    for c in money:
        out[c] = out[c].map(lambda v: "" if pd.isna(v) else f"₪{v:,.0f}")
    for c in pct:
        out[c] = out[c].map(lambda v: "" if pd.isna(v) else f"{v:.2%}")
    st.dataframe(out, hide_index=True, width="stretch")

def ordered(present, order):
    """Known names in the summary's order, then anything it does not list."""
    present = list(dict.fromkeys(present))
    return [x for x in order if x in present] + [x for x in present if x not in order]


with tab_sum:
    funds = st.radio(T["funds"], ["all", "nopension", "liquid"], horizontal=True, format_func=lambda f: T[f"f_{f}"])
    keep = {"all": lambda r: True, "nopension": lambda r: r["category"] != "פנסיה",
            "liquid": lambda r: r.get("liquid") is True}[funds]
    shown = [r for r in data["rows"] if keep(r)]
    st.caption(f"**{shek(sum(r['balance'] for r in shown))}** · {T[f'n_{funds}']}")
    mix = pd.DataFrame(shown).pivot_table(index="provider", columns="category", values="balance", aggfunc="sum")
    mix = mix[ordered(mix.columns, data.get("category_order", []))]
    sums = mix.sum(axis=1).sort_values(ascending=False)
    fig = px.bar(sums[::-1].rename("balance").reset_index(), x="balance", y="provider", orientation="h",
                 title=T["managed"], text_auto=",.0f", color_discrete_sequence=["#0984e3"],
                 labels={"balance": "₪", "provider": ""})
    fig.update_layout(**BAR, height=280)
    st.plotly_chart(fig, width="stretch")
    cats = list(mix.columns)
    mix = mix.loc[sums.index].assign(**{T["total"]: sums, T["share_shown"]: sums / sums.sum()})
    mix.loc[T["total"]] = mix.sum()
    show(mix.rename_axis(T["p_provider"]).reset_index(), money=(*cats, T["total"]), pct=(T["share_shown"],))
    st.markdown("---")
    g = st.radio(T["group"], ["by_cat", "by_prov", "by_owner"], horizontal=True,
                 format_func=lambda x: T[{"by_cat": "g_cat", "by_prov": "g_prov", "by_owner": "g_owner"}[x]])
    df = pd.DataFrame(data[g]).sort_values("balance")
    c1, c2 = st.columns(2)
    with c1:
        fig = px.bar(df, x="balance", y="name", orientation="h", title=T["where"],
                     color_discrete_sequence=["#0984e3"], labels={"balance": "₪", "name": ""})
        fig.update_layout(**BAR)
        st.plotly_chart(fig, width="stretch")
    with c2:
        fig = px.bar(df.sort_values("fee"), x="fee", y="name", orientation="h", title=T["fees"],
                     color_discrete_sequence=["#0984e3"], labels={"fee": "₪", "name": ""},
                     hover_data={"rate": ":.2%"})
        fig.update_layout(**BAR)
        st.plotly_chart(fig, width="stretch")
    tbl = df.sort_values("balance", ascending=False).assign(share=lambda x: x["balance"] / tot["balance"])
    show(tbl[["name", "balance", "share", "deposit", "fee", "rate", "count"]].rename(columns={
            "name": T["name"], "balance": T["balance"], "share": T["share"], "deposit": T["deposit"],
            "fee": T["fee"], "rate": T["rate"], "count": T["count"]}),
         money=(T["balance"], T["deposit"], T["fee"]), pct=(T["share"], T["rate"]))
    ex = pd.DataFrame(data["exposure"]).sort_values("balance")
    fig = px.bar(ex, x="balance", y="name", orientation="h", title=T["exposure"],
                 color_discrete_sequence=["#0984e3"], labels={"balance": "₪", "name": ""})
    fig.update_layout(**BAR)
    st.plotly_chart(fig, width="stretch")

with tab_trade:
    ret = data.get("trading_returns")  # optional: older summaries do not have it
    if isinstance(ret, dict):
        st.markdown(f"#### {T['r_title'].format(as_of=ret.get('as_of', ''))}")
        rc = st.columns(4)
        for col, key in zip(rc, ("month", "year", "trailing_12m", "since_inception")):
            v = ret.get(key)
            col.metric(T[f"r_{key}"], "" if not isinstance(v, (int, float)) else f"{v:.2%}")
        st.caption(T["r_note"])
    h = pd.DataFrame(data["holdings"])
    h["unrealized"] = h["pnl"] / h["cost"]
    h["weight"] = h["value"] / h["value"].sum()
    cols = {"name": T["h_name"], "region": T["h_region"], "qty": T["h_qty"], "cost": T["h_cost"],
            "pnl": T["h_pnl"], "value": T["h_value"], "unrealized": T["h_unrealized"], "weight": T["h_weight"]}
    show(h[list(cols)].sort_values("value", ascending=False).rename(columns=cols),
         money=(T["h_cost"], T["h_pnl"], T["h_value"]), pct=(T["h_unrealized"], T["h_weight"]))



def tracks_text(tracks) -> str:
    return " · ".join(f"{t['name']} {t['pct']:.0%}" for t in tracks or [])


with tab_rows:
    # One table per product type, so provident funds and investment provident funds never mix.
    rows = data["rows"]
    owners = ordered([r["owner"] for r in rows], [o["name"] for o in data["by_owner"]])
    who = st.radio(T["g_owner"], [None] + owners, horizontal=True, format_func=lambda o: o or T["all"])
    rows = [r for r in rows if who is None or r["owner"] == who]
    for cat in ordered([r["category"] for r in rows], data.get("category_order", [])):
        items = sorted((r for r in rows if r["category"] == cat), key=lambda r: -r["balance"])
        bal, fee = sum(r["balance"] for r in items), sum(r["annual_fee"] for r in items)
        st.markdown(f"#### {cat}")
        st.caption(f"{shek(bal)} · {bal / tot['balance']:.1%} {T['of_assets']} · "
                   f"{T['per_year']}: {shek(fee)} ({fee / bal if bal else 0:.2%})")
        show(pd.DataFrame([{
            T["g_owner"]: r["owner"], T["p_product"]: r["product"], T["p_provider"]: r["provider"],
            T["balance"]: r["balance"],
            T["deposit"]: T["unknown"] if r.get("deposit_unknown") else shek(r["monthly_deposit"]),
            T["p_acc"]: r["fee_acc"], T["p_dep"]: r["fee_dep"], T["fee"]: r["annual_fee"],
            T["p_tracks"]: tracks_text(r.get("tracks")) or (
                r["track"] if r["fee_acc"] is None else f"{r['track']} ({T['no_split']})"),
            T["p_target"]: tracks_text(r.get("target_tracks")),
            T["p_src"]: r.get("fee_source", ""), T["p_as_of"]: r["as_of"],
        } for r in items]), money=(T["balance"], T["fee"]), pct=(T["p_acc"], T["p_dep"]))

with tab_ins:
    ins = data["insurance"]
    for kind in ordered([i.get("kind", T["other"]) for i in ins], data.get("insurance_order", [])):
        items = [i for i in ins if i.get("kind", T["other"]) == kind]
        st.markdown(f"#### {kind}")
        st.caption(f"{shek(sum(i['monthly'] or 0 for i in items))} {T['per_month']}")
        show(pd.DataFrame([{
            T["i_cover"]: i["cover"], T["i_insured"]: i["insured"], T["p_provider"]: i["provider"],
            T["i_channel"]: i["channel"], T["i_amount"]: i["amount"], T["i_monthly"]: i["monthly"],
            T["i_start"]: i["start"], T["i_end"]: i["end"], T["i_status"]: i["status"],
        } for i in items]).astype({T["i_monthly"]: "float"}), money=(T["i_monthly"],))


def edit_form():
    """Edit one product's fees and tracks. Widget keys carry the file version, so a save resets the form."""
    flash = st.session_state.pop("inv_edit_flash", None)
    if flash:
        st.success(T[flash])
        st.toast(T[flash], icon="✅")  # the banner sits above the form and may be scrolled out of view
    # Streamlit listens on every network interface by default; ip_address is None only for localhost.
    if st.context.ip_address is not None:
        st.info(T["e_local"])
        return
    src = source_path(path)
    try:
        source, version = load_source(src)
    except EditError as e:
        st.error(T[e.code])
        return
    products = {s["id"]: s for s in source["savings"]}
    pid = st.selectbox(T["e_pick"], list(products), format_func=lambda i: " · ".join(
        [products[i]["owner"], products[i]["product"], products[i]["provider"], shek(products[i]["balance"])]))
    prod, key = products[pid], f"{pid}_{version[:12]}"
    with st.form(f"inv_edit_{key}"):
        st.caption(T["e_help"])
        c1, c2, c3 = st.columns(3)
        acc = c1.number_input(T["e_acc"], 0.0, 9.99, float(prod["fee_acc"] * 100), 0.01, "%.3f", key=f"acc_{key}")
        dep = c2.number_input(T["e_dep"], 0.0, 9.99, float(prod["fee_dep"] * 100), 0.01, "%.3f", key=f"dep_{key}")
        fsrc = c3.text_input(T["e_src"], prod.get("fee_source", ""), max_chars=120, key=f"src_{key}")
        st.markdown(f"**{T['e_tracks']}**")
        frame = pd.DataFrame(track_rows(prod), columns=["name", "pct", "exposure"]).astype(
            {"name": "object", "pct": "float", "exposure": "object"})
        edited = st.data_editor(frame, num_rows="dynamic", hide_index=True, width="stretch", key=f"trk_{key}", column_config={
            "name": st.column_config.TextColumn(T["e_name"], max_chars=120, width="medium"),
            "pct": st.column_config.NumberColumn(T["e_pct"], min_value=0.0, max_value=100.0, format="%.2f%%"),
            "exposure": st.column_config.SelectboxColumn(T["e_exp"], options=EXPOSURES)})
        tsrc = st.text_input(T["e_tsrc"], prod.get("tracks_source", ""), max_chars=120, key=f"tsrc_{key}")
        submitted = st.form_submit_button(T["e_save"], type="primary")
    if not submitted:
        return
    try:
        changed = save_product(src, version, pid, fee_acc_pct=acc, fee_dep_pct=dep, fee_source=fsrc,
                               tracks=edited.to_dict("records"), tracks_source=tsrc)
    except EditError as e:
        st.error(f"{T[e.code]} {e.detail}".strip())
        return
    if not changed:
        st.info(T["e_same"])
        return
    load_summary.clear()
    st.session_state["inv_edit_flash"] = "e_saved"
    st.rerun()


def action_items():
    """Questions and reminders for the agent. Same localhost rule as the edit form."""
    if st.session_state.pop("inv_items_flash", False):
        st.success(T["a_saved"])
        st.toast(T["a_saved"], icon="✅")
    if st.context.ip_address is not None:
        st.info(T["e_local"])
        return
    src = items_path(path)
    try:
        items, version = load_items(src)
    except EditError as e:
        st.error(T[e.code])
        return
    m = st.columns(4)
    m[0].metric(T["a_open"], sum(i["status"] == "open" for i in items))
    m[1].metric(T["a_urgent"], sum(i["status"] == "open" and i["urgent"] for i in items))
    m[2].metric(T["a_sent"], sum(i["status"] == "sent" for i in items))
    m[3].metric(T["a_done"], sum(i["status"] == "done" for i in items))

    kinds, statuses = {k: T[f"k_{k}"] for k in KINDS}, {s: T[f"s_{s}"] for s in STATUSES}
    cols = ["text", "topic", "kind", "status", "urgent", "due", "answer"]
    frame = pd.DataFrame(items, columns=cols).astype({c: "object" for c in cols})
    frame["kind"], frame["status"] = frame["kind"].map(kinds), frame["status"].map(statuses)
    frame["urgent"], frame["due"] = frame["urgent"].astype(bool), pd.to_datetime(frame["due"])
    with st.form(f"inv_items_{version[:12]}"):
        st.caption(T["a_help"])
        edited = st.data_editor(
            frame, num_rows="dynamic", hide_index=True, width="stretch", height=620,
            column_order=["status", "urgent", "text", "topic", "kind", "due", "answer"],
            key=f"items_{L}_{version[:12]}", column_config={
                "text": st.column_config.TextColumn(T["a_col_text"], max_chars=400, width=400),
                "topic": st.column_config.TextColumn(T["a_col_topic"], max_chars=60, width=150),
                "kind": st.column_config.SelectboxColumn(T["a_col_kind"], options=list(kinds.values()),
                                                         default=kinds["question"], width="small"),
                "status": st.column_config.SelectboxColumn(T["a_col_status"], options=list(statuses.values()),
                                                           default=statuses["open"], width="small"),
                "urgent": st.column_config.CheckboxColumn(T["a_col_urgent"], default=False, width="small"),
                "due": st.column_config.DateColumn(T["a_col_due"], format="DD/MM/YYYY", width="small"),
                "answer": st.column_config.TextColumn(T["a_col_answer"], max_chars=600, width="medium")})
        submitted = st.form_submit_button(T["e_save"], type="primary")
    if submitted:
        rows = edited.assign(kind=edited["kind"].map({v: k for k, v in kinds.items()}),
                             status=edited["status"].map({v: k for k, v in statuses.items()})).to_dict("records")
        try:
            if save_items(src, version, rows):
                st.session_state["inv_items_flash"] = True
                st.rerun()
            st.info(T["e_same"])
        except EditError as e:
            st.error(f"{T[e.code]} {e.detail}".strip())

    st.markdown(f"#### {T['a_msg']}")
    msg = agent_message(items, T["a_greet"], {k: T[f"a_h_{k}"] for k in ("question", "reminder")})
    if not msg:
        st.caption(T["a_none"])
        return
    st.caption(T["a_msg_note"])
    st.code(f"{msg}\n\n{T['a_bye']}", language=None, wrap_lines=True)


with tab_act:
    action_items()

with tab_edit:
    edit_form()
