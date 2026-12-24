"""Plain words: a stored key as a name, and what went wrong with another service (a mail server, WhatsApp, a platform's API) as a sentence for the person who set it up."""
import smtplib
import socket
import ssl

import httpx


# short forms and names that aren't written like other words (components/Badges.jsx labelize has the same list)
SPELLING = {"ai": "AI", "api": "API", "ceo": "CEO", "crm": "CRM", "fmcg": "FMCG", "gst": "GST", "hr": "HR", "kt": "KT", "linkedin": "LinkedIn", "pm": "PM", "saas": "SaaS",
            "seo": "SEO", "sim": "SIM", "sms": "SMS", "tiktok": "TikTok", "ui": "UI", "upi": "UPI", "url": "URL", "ux": "UX", "whatsapp": "WhatsApp", "youtube": "YouTube"}


def words(key: str) -> str:
    """'linkedin_ads' → 'LinkedIn Ads'."""
    return " ".join(SPELLING.get(w.lower(), w[:1].upper() + w[1:]) for w in (key or "").replace("_", " ").split())


def _their_words(e: smtplib.SMTPResponseException) -> str:
    said = e.smtp_error.decode(errors="replace") if isinstance(e.smtp_error, bytes) else str(e.smtp_error or "")
    return " ".join(said.split())[:160]


def plain_error(e: BaseException, who: str = "The other service") -> str:
    if isinstance(e, smtplib.SMTPAuthenticationError):
        return f"{who} refused the login. Check the username and password (Gmail and Outlook want an app password). It said: {_their_words(e)}"
    if isinstance(e, smtplib.SMTPRecipientsRefused):
        return f"{who} doesn't accept the address {', '.join(e.recipients)[:120]}."
    if isinstance(e, smtplib.SMTPResponseException):          # the From address, the message, too many at once…
        return f"{who} refused it: {_their_words(e) or e.smtp_code}"
    if isinstance(e, smtplib.SMTPServerDisconnected):
        return f"{who} closed the connection. Check the port and the security setting."
    if isinstance(e, socket.gaierror) or "name or service not known" in str(e).lower() or "getaddrinfo" in str(e).lower():
        return f"{who} wasn't found. Check the server's name."
    if isinstance(e, (TimeoutError, httpx.TimeoutException)):
        return f"{who} didn't answer in time. Check the server's name and port, then try again."
    if isinstance(e, ssl.SSLError):
        return f"The secure connection to {who[0].lower() + who[1:]} failed. Check the port and the security setting."
    if isinstance(e, (OSError, httpx.HTTPError, smtplib.SMTPException)):
        return f"{who} couldn't be reached. Check the server's name and port, then try again."
    if isinstance(e, RuntimeError) and str(e):                # written by us
        return str(e)
    return f"Something went wrong on our side ({type(e).__name__}). Try again."
