import os
from dotenv import load_dotenv
from openai import AzureOpenAI
import pandas as pd

# Fix SSL certificates for corporate proxy (Netskope)
from utils.ssl_fix import setup_ssl_certificates
setup_ssl_certificates()

load_dotenv()

from tools.analysis_history import get_comparison_insights, save_monthly_analysis
from tools.balance_tracker import update_balance
from tools.month_totals import compute_month_totals, split_month, net_spending_by
from tools.translations import cat_display, sub_display
from tools.insight_context import build_insight_context, format_context_he, load_ledger

class FinancialAnalystAgent:
    def __init__(self):
        self.client = AzureOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION")
        )
        # The analyst can use a stronger deployment than the classifier.
        self.deployment_name = (os.getenv("AZURE_OPENAI_ANALYST_DEPLOYMENT")
                                or os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME"))

    def _complete(self, system_prompt: str, user_prompt: str):
        messages = [{"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt}]
        try:
            return self.client.chat.completions.create(
                model=self.deployment_name, messages=messages, temperature=0.4)
        except Exception as e:
            # Reasoning deployments (o-series, gpt-5) reject a custom temperature.
            if 'temperature' not in str(e):
                raise
            return self.client.chat.completions.create(model=self.deployment_name, messages=messages)

    def generate_monthly_story(self, current_df: pd.DataFrame, month_year: str = None, lang: str = 'he') -> str:
        """Analyzes the classified dataframe and generates a narrative story."""
        
        # ── Sign convention: negative = expense, positive = income/refund ──
        # ── Excluded=True transactions are SKIPPED from all calculations ──
        
        # Income, net spending (refunds reduce spending, they are not income)
        # and investments all come from one shared calculation.
        income_df, expenses_df, investments_df = split_month(current_df)
        totals = compute_month_totals(current_df)
        income = totals['income']
        expenses = totals['expenses']
        investments = totals['investments']

        # Debug output (amounts only — no descriptions in logs)
        print(f"\n💰 Financial Breakdown:")
        print(f"  Total Income: ₪{income:,.2f}")
        print(f"  Total Expenses: ₪{expenses:,.2f} ({len(expenses_df)} transactions, refunds ₪{totals['refunds']:,.2f} netted)")
        print(f"  Total Investments: ₪{investments:,.2f} ({len(investments_df)} transactions)")
        # 4. Net Savings = Income - Expenses (investments are separate, NOT subtracted)
        # Investments are lump-sum transfers to brokerage accounts — they represent
        # wealth allocation, not consumption. The "savings" metric should show
        # how much more you earned than you spent on living expenses.
        net_savings = income - expenses
        savings_rate = (net_savings / income * 100) if income > 0 else 0
        
        print(f"  Net Savings: ₪{net_savings:,.2f} ({savings_rate:.1f}%)")
        
        # 5. Groupings for the prompt
        expenses_by_category = net_spending_by(expenses_df, 'Category')
        top_subcategories = net_spending_by(expenses_df, 'Sub_Category').head(10)
        
        investments_breakdown = ""
        if investments > 0:
            investments_by_desc = investments_df.groupby('Description')['Amount'].apply(lambda x: x.abs().sum()).sort_values(ascending=False)
            investments_breakdown = "\n**💎 השקעות וחסכונות לטווח ארוך (לא נספרים כהוצאות!):**\n"
            for desc, amount in investments_by_desc.items():
                if amount > 0:
                    investments_breakdown += f"- {desc}: ₪{amount:,.2f}\n"
            investments_breakdown += f"**סה\"כ השקעות שבוצעו החודש:** ₪{investments:,.2f}\n"
        
        expense_details = "**פירוט הוצאות שוטפות לפי קטגוריה:**\n"
        for category, amount in expenses_by_category.items():
            if amount > 0:
                expense_details += f"- {cat_display(category, 'he')}: ₪{amount:,.2f}\n"
        
        expense_details += "\n**תתי-קטגוריות בולטות בהוצאות:**\n"
        for subcategory, amount in top_subcategories.items():
            if amount > 0:
                expense_details += f"- {sub_display(subcategory, 'he')}: ₪{amount:,.2f}\n"
        
        expense_details += investments_breakdown
        
        # History integration
        comparison_text = ""
        if month_year:
            comparison_text = get_comparison_insights(month_year, income, expenses, net_savings, savings_rate)
            save_monthly_analysis(
                month_year=month_year, income=income, expenses=expenses,
                net_savings=net_savings, savings_rate=savings_rate,
                top_expenses=top_subcategories.to_dict()
            )
            # Update running balance
            update_balance(month_year, income, expenses, investments, net_savings)
        
        month_context_he = f" לחודש {month_year}" if month_year else ""
        month_context_en = f" for {month_year}" if month_year else ""

        # Investment messaging is decided in CODE, not by an LLM conditional.
        # LLMs cannot reliably evaluate "if investments > savings" and will
        # otherwise parrot "you invested a massive ₪0.00" when nothing was
        # invested. So: only surface investments when there actually were any.
        if investments > 0:
            invest_line_he = f"\n            - 💎 **הון שהופקד להשקעות החודש:** ₪{investments:,.2f}"
            invest_guidance_he = (
                f'2. החודש הופקדו ₪{investments:,.2f} להשקעות — ציין זאת כניהול הון חיובי. '
                f'אל תמציא מהיכן הגיע הכסף.\n'
                f'            3. לעולם אל תציג את ההשקעות כהפסד או כגירעון בעו"ש.'
            )
            invest_line_en = f"\n            - 💎 **Capital invested this month:** ₪{investments:,.2f}"
            invest_guidance_en = (
                f'2. ₪{investments:,.2f} was invested this month — note it as positive capital '
                f'management. Do not invent where the money came from.\n'
                f'            3. Never present investments as a loss or account deficit.'
            )
        else:
            invest_line_he = ""
            invest_guidance_he = (
                '2. החודש לא בוצעו השקעות. אל תזכיר השקעות כלל, אל תברך על השקעה, '
                'ובשום אופן אל תכתוב שהושקע סכום כלשהו (גם לא ₪0).'
            )
            invest_line_en = ""
            invest_guidance_en = (
                '2. No investments were made this month. Do NOT mention investments at all, '
                'do not congratulate on investing, and never state that any amount was invested (not even ₪0).'
            )

        # 6. Deeper facts, computed in code (vs baseline, merchants, recurring)
        try:
            ctx = build_insight_context(current_df, load_ledger(), month_year) if month_year \
                else build_insight_context(current_df, pd.DataFrame(), '')
            deep_facts = format_context_he(ctx)
        except Exception as e:  # never block the story on the extra context
            print(f"  ⚠️ insight context failed: {type(e).__name__}")
            deep_facts = ""

        language_rule = (
            "כתוב בעברית, Markdown נקי, כותרות קצרות ומעט אימוג'ים."
            if lang == 'he' else
            "Write in English, clean Markdown, short headings and few emojis. The data below is in Hebrew; translate names as needed."
        )
        system_prompt = f"""אתה אנליסט פיננסי משפחתי חד וישיר של טל ורעות. המטרה: לעזור להם להבין לאן הכסף הלך ומה כדאי לשנות, לא להחמיא.

כללים:
- השתמש רק במספרים שבנתונים. מותר לחבר, לחסר ולחשב אחוזים מהם, ואסור להמציא מספרים.
- כל תובנה חייבת לכלול: מה קרה (עם ₪), לעומת מה (ממוצע/חודש קודם), הסבר אפשרי (סמן "השערה" אם זה ניחוש), ופעולה קונקרטית עם הערכת חיסכון ב-₪.
- העדף שינויים חריגים (⚑), בתי עסק חדשים וחיובים קבועים שהשתנו על פני חזרה על סכומי קטגוריות.
- הסבר שינוי בקטגוריה רק באמצעות בתי העסק שמופיעים אצלה ("החודש בעיקר: ..."). לעולם אל תייחס לקטגוריה בית עסק שמסומן בקטגוריה אחרת [בסוגריים המרובעים].
- הצע "חיסכון אפשרי" רק להוצאה שעלתה או שאפשר לצמצם. על הוצאה שירדה כתוב שהיא ירדה, בלי סכום חיסכון.
- השתמש בשמות הקטגוריות בעברית בדיוק כפי שהם מופיעים בנתונים.
- חיובים חד-פעמיים גדולים: ציין אותם בנפרד כדי שלא יעוותו את התמונה השוטפת.
- חיוב קבוע שלא הופיע הוא קודם כל סימן לנתונים חסרים (קובץ כרטיס חסר או חלקי), לא חיסכון. אם יש ⚠️ על כרטיס, פתח בזה והמלץ להשלים את הקובץ לפני שמסיקים מסקנות.
- "חיסכון נטו" = הכנסות פחות הוצאות מחיה. השקעות הן סעיף נפרד ולא הוצאה.
- אם הנתונים לא מספיקים למסקנה, אמור זאת במשפט אחד.
- אתה לא יועץ השקעות מורשה: אל תמליץ על מוצרים פיננסיים ספציפיים.
- {language_rule}

מבנה התשובה:
## השורה התחתונה
2-3 משפטים: איך היה החודש לעומת הרגיל, ומה הדבר האחד הכי חשוב.
## תובנות
3 עד 5 תובנות. כל אחת: כותרת מודגשת, 2-4 שורות לפי הכללים.
## חיובים קבועים ומנויים
מה השתנה, מה חסר, מה כדאי לבדוק.
## יעד לחודש הבא
יעד אחד מדיד (קטגוריה + סכום) שנובע מהנתונים.
"""
        user_prompt = f"""📊 **נתוני{month_context_he}:**
- הכנסות: ₪{income:,.2f}
- הוצאות מחיה נטו (החזרים קוזזו): ₪{expenses:,.2f}
- חיסכון נטו: ₪{net_savings:,.2f} (שיעור חיסכון {savings_rate:.1f}%){invest_line_he}

{expense_details}
{comparison_text}

{deep_facts}

הנחיה לגבי השקעות: {invest_guidance_he}
"""

        try:
            response = self._complete(system_prompt, user_prompt)
            return response.choices[0].message.content
        except Exception as e:
            return f"⚠️ Could not generate analyst insights: {e}"