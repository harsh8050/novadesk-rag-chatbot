"""Generate the sample NovaDesk knowledge base (PDF + Markdown) into ./knowledge.

NovaDesk is a fictional help-desk SaaS company used for the demo. Run:

    python scripts/build_sample_docs.py

Requires `fpdf2` (in backend/requirements-dev.txt). The generated files are
committed, so you only need this if you change the content below.
"""
from __future__ import annotations

import json
from pathlib import Path

from fpdf import FPDF

OUT = Path(__file__).resolve().parents[1] / "knowledge"

DOCS: dict[str, dict] = {
    "Product Setup Guide": {
        "category": "Product",
        "intro": "This guide walks a new NovaDesk administrator through the first day of setup.",
        "sections": [
            ("Creating your workspace",
             "Sign up at app.novadesk.example and choose a workspace name. The workspace name becomes your "
             "help center address, for example acme.novadesk.example. You can change the workspace name later "
             "under Settings, General, but old help center links will stop working after 30 days."),
            ("Inviting your team",
             "To add more agents to your workspace, open Settings, select Team, then click Invite agents. Enter one email address per line and choose "
             "a role for each person. Admins can change billing and settings, Agents can answer tickets, and "
             "Light agents can only add internal notes. Invitations expire after 7 days and can be resent from "
             "the same page."),
            ("Connecting your email inbox",
             "Go to Settings, Channels, Email and click Connect inbox. NovaDesk supports Google Workspace (Gmail) and "
             "Microsoft 365 (Outlook) with one-click sign in, or any other provider by forwarding mail to your unique "
             "NovaDesk forwarding address. After connecting, send a test email to confirm that a ticket is created."),
            ("Setting up the help widget",
             "Open Settings, Channels, Web widget. Choose a color and greeting, then copy the embed snippet and "
             "paste it before the closing body tag on every page of your website. The widget appears within a "
             "few minutes. You can restrict the widget to specific domains under Allowed domains."),
            ("Configuring business hours",
             "Under Settings, Business hours you can set working days, hours, holidays and a time zone. Tickets "
             "that arrive outside business hours receive an automatic reply that tells customers when the team "
             "will be back online."),
        ],
    },
    "Subscription Guide": {
        "category": "Billing",
        "intro": "How NovaDesk subscriptions work and how to manage your plan.",
        "sections": [
            ("Plans overview",
             "NovaDesk offers three plans: Starter, Growth and Scale. Every plan is billed per agent seat. "
             "Light agents are free on all plans. See the Pricing Guide for current prices."),
            ("Viewing your current plan",
             "Admins can see the current plan, number of seats and next renewal date under Settings, "
             "Billing & Plan. Agents without admin rights cannot open the billing page."),
            ("Upgrading or changing your plan",
             "To upgrade your subscription, open Settings, select Billing & Plan, then choose the plan you want "
             "to upgrade to. Upgrades take effect immediately and the price difference is prorated for the rest "
             "of the current billing period. You can also add agent seats on the same page at any time."),
            ("Downgrading your plan",
             "Downgrades take effect at the end of the current billing period. Features that are not part of "
             "the lower plan, such as SSO or custom roles, are switched off on the renewal date. Remove extra "
             "seats before downgrading if the new plan has a lower seat limit."),
            ("Cancelling your subscription",
             "An admin can cancel from Settings, Billing & Plan by clicking Cancel subscription. Your workspace "
             "stays active until the end of the paid period. After cancellation, data is kept for 60 days and "
             "can be exported at any time during that window."),
            ("Invoices and payment methods",
             "Invoices are emailed to the billing contact and are available to download under Billing & Plan, "
             "Invoices. NovaDesk accepts major credit cards. Annual Scale customers can also pay by bank "
             "transfer against an invoice."),
        ],
    },
    "Pricing Guide": {
        "category": "Billing",
        "intro": "Current NovaDesk prices, trials and discounts.",
        "sections": [
            ("Plans and prices",
             "Starter costs $19 per agent per month and includes email tickets and the help widget. Growth costs "
             "$49 per agent per month and adds automations, a knowledge base and reporting. Scale costs $89 per "
             "agent per month and adds SSO, custom roles, audit logs and a dedicated success manager."),
            ("Trial eligibility",
             "A 14-day free trial is available for new workspaces. The trial includes every Growth plan feature "
             "and does not require a credit card. Each company can use one free trial. At the end of the trial "
             "the workspace becomes read-only until a plan is chosen."),
            ("Annual billing discount",
             "Paying annually saves 20 percent compared with monthly billing on every plan. You can switch from "
             "monthly to annual billing under Billing & Plan, and the change applies from the next renewal date."),
            ("Discounts for nonprofits and startups",
             "Registered nonprofits receive 30 percent off any plan. Startups in a recognised accelerator "
             "program can apply for 50 percent off the first year. Contact the sales team with proof of "
             "eligibility to request a discount."),
        ],
    },
    "Troubleshooting Guide": {
        "category": "Support",
        "intro": "Fixes for the most common NovaDesk problems.",
        "sections": [
            ("Emails are not creating tickets",
             "First check Settings, Channels, Email to confirm the inbox shows Connected. If you use forwarding, "
             "make sure the forwarding rule sends to your NovaDesk forwarding address and that your mail "
             "provider has not marked it as spam. Reconnecting the inbox fixes most expired Google or Microsoft "
             "sign-ins."),
            ("The help widget is not showing",
             "If the widget is not showing on your site, confirm the embed snippet is placed before the closing "
             "body tag and that your website domain is listed under Allowed domains. Browser ad blockers can hide the widget, so test in a private "
             "window. Changes can take up to five minutes to appear because of caching."),
            ("Resetting your password",
             "Click Forgot password on the sign-in page and enter your work email. The reset link is valid "
             "for one hour. If your company uses SSO, passwords are managed by your identity provider and you "
             "should contact your IT team instead."),
            ("The dashboard is slow",
             "Large date ranges in reports can be slow to load. Narrow the date range or use saved views. "
             "Clearing the browser cache and disabling heavy browser extensions also helps. Check "
             "status.novadesk.example for any ongoing incident."),
            ("Contacting support",
             "Customers on every plan can email support@novadesk.example. Growth and Scale customers can also "
             "use live chat from the help menu inside the app, available on weekdays from 8am to 8pm UTC."),
        ],
    },
    "Security FAQ": {
        "category": "FAQ",
        "intro": "Answers to common security and privacy questions about NovaDesk.",
        "sections": [
            ("How is my data encrypted?",
             "All data is encrypted in transit with TLS 1.2 or newer and encrypted at rest with AES-256. "
             "Encryption keys are rotated automatically and managed in a dedicated key management service."),
            ("Where is my data stored?",
             "Customer data is hosted in the European Union by default. Scale customers can choose United "
             "States hosting when the workspace is created. Data does not move between regions afterwards."),
            ("Does NovaDesk support single sign-on?",
             "Yes. SAML single sign-on with providers such as Okta, Microsoft Entra ID and Google Workspace is "
             "available on the Scale plan. Admins configure it under Settings, Security, Single sign-on."),
            ("Can we require two-factor authentication?",
             "Two-factor authentication is available on every plan. Admins can make it mandatory for all "
             "agents under Settings, Security."),
            ("How long are backups kept?",
             "Encrypted backups are taken every day and kept for 35 days. Deleted tickets can be restored by "
             "support within 14 days of deletion."),
            ("Which compliance certifications do you have?",
             "NovaDesk is SOC 2 Type II certified and GDPR compliant. A data processing agreement is available "
             "to every customer and can be signed from Settings, Security, Compliance."),
        ],
    },
}

REFUND_POLICY_MD = """# Refund Policy

How NovaDesk handles refunds for subscriptions.

## Monthly plans

Monthly subscriptions are not refunded for partial months. When you cancel, the workspace stays active until the end of the period you already paid for.

## Annual plans

Annual subscriptions can be refunded in full within 30 days of the first payment. After 30 days, unused months are not refunded, but you keep access until the end of the annual term.

## Billing mistakes

If you were charged twice or charged for seats you removed before the renewal date, contact billing@novadesk.example within 60 days and the extra amount is refunded to the original payment method within 10 business days.
"""


class GuidePDF(FPDF):
    def __init__(self, title: str):
        super().__init__(format="A4")
        self.doc_title = title
        self.set_margins(20, 20, 20)
        self.set_auto_page_break(True, margin=20)

    def footer(self) -> None:
        self.set_y(-14)
        self.set_font("Helvetica", size=8)
        self.set_text_color(140, 120, 110)
        self.cell(0, 6, f"NovaDesk  |  {self.doc_title}  |  page {self.page_no()}", align="C")


def build_pdf(title: str, spec: dict) -> Path:
    pdf = GuidePDF(title)
    pdf.set_title(title)
    pdf.set_author("NovaDesk (sample data)")
    pdf.add_page()
    pdf.set_font("Helvetica", "B", 22)
    pdf.set_text_color(40, 30, 25)
    pdf.cell(0, 12, title, new_x="LMARGIN", new_y="NEXT")
    pdf.set_font("Helvetica", size=10)
    pdf.set_text_color(160, 70, 45)
    pdf.cell(0, 6, f"Category: {spec['category']}", new_x="LMARGIN", new_y="NEXT")
    pdf.ln(3)
    pdf.set_font("Helvetica", size=11)
    pdf.set_text_color(60, 55, 50)
    pdf.multi_cell(0, 6, spec["intro"], new_x="LMARGIN", new_y="NEXT")
    for i, (heading, body) in enumerate(spec["sections"], start=1):
        pdf.ln(4)
        pdf.set_font("Helvetica", "B", 13)
        pdf.set_text_color(40, 30, 25)
        pdf.cell(0, 8, f"{i}. {heading}", new_x="LMARGIN", new_y="NEXT")
        pdf.set_font("Helvetica", size=11)
        pdf.set_text_color(60, 55, 50)
        pdf.multi_cell(0, 6, body, new_x="LMARGIN", new_y="NEXT")
    path = OUT / f"{title}.pdf"
    pdf.output(str(path))
    return path


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    for title, spec in DOCS.items():
        print("wrote", build_pdf(title, spec).name)
    (OUT / "Refund Policy.md").write_text(REFUND_POLICY_MD, encoding="utf-8")
    print("wrote Refund Policy.md")
    catalog = {f"{title}.pdf": spec["category"] for title, spec in DOCS.items()}
    catalog["Refund Policy.md"] = "Billing"
    (OUT / "catalog.json").write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
    print("wrote catalog.json")


if __name__ == "__main__":
    main()
