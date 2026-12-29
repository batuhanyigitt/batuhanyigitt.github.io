"""The few e-mails the platform sends itself: invitation, new password, new account, and a shop's answer to a customer.
Off without SMTP settings."""

from __future__ import annotations

import logging
import re
import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage
from email.utils import formataddr, make_msgid
from typing import Literal

LOG = logging.getLogger("agentready.mail")
Language = Literal["en", "pl"]
Kind = Literal["invite", "reset", "signup", "known"]

TEXTS: dict[str, dict[str, tuple[str, str]]] = {
    "en": {
        "invite": ("You are invited to {organization}",
                   "Hello{name},\n\nyou can now work in {organization} on AgentReady. Choose your password here:\n\n"
                   "{link}\n\nThe link works once, for 7 days. You did not expect this? Then ignore this e-mail."),
        "reset": ("Choose a new password",
                  "Hello{name},\n\nsomebody asked for a new password for this e-mail address. Choose it here:\n\n"
                  "{link}\n\nThe link works once, for 1 hour. It was not you? Then ignore this e-mail. Your password "
                  "stays the same."),
        "signup": ("Finish your AgentReady account",
                   "Hello{name},\n\none step is left: choose your password. Then your free trial starts.\n\n{link}\n\n"
                   "The link works once, for 24 hours. It was not you? Then ignore this e-mail. Nothing is created."),
        "known": ("You already have an AgentReady account",
                  "Hello{name},\n\nsomebody tried to open a new account with this e-mail address, but you already "
                  "have one. Sign in here:\n\n{link}\n\nForgot your password? The same page has a link for that."),
    },
    "pl": {
        "invite": ("Zaproszenie do {organization}",
                   "Dzień dobry{name},\n\nmożesz już pracować w {organization} w AgentReady. Ustaw swoje hasło:\n\n"
                   "{link}\n\nLink działa jeden raz, przez 7 dni. Nie spodziewasz się tej wiadomości? Zignoruj ją."),
        "reset": ("Ustaw nowe hasło",
                  "Dzień dobry{name},\n\nktoś poprosił o nowe hasło dla tego adresu e-mail. Ustaw je:\n\n{link}"
                  "\n\nLink działa jeden raz, przez 1 godzinę. To nie Ty? Zignoruj tę wiadomość. "
                  "Hasło się nie zmieni."),
        "signup": ("Dokończ zakładanie konta AgentReady",
                   "Dzień dobry{name},\n\nzostał jeden krok: ustaw hasło. Potem zacznie się bezpłatny okres próbny."
                   "\n\n{link}\n\nLink działa jeden raz, przez 24 godziny. To nie Ty? Zignoruj tę wiadomość. Nic nie "
                   "powstanie."),
        "known": ("Masz już konto AgentReady",
                  "Dzień dobry{name},\n\nktoś próbował założyć nowe konto na ten adres e-mail, ale masz już konto. "
                  "Zaloguj się tutaj:\n\n{link}\n\nNie pamiętasz hasła? Na tej samej stronie jest link do zmiany."),
    },
}


def plain_name(name: str) -> str:
    """Anyone can type a name in the sign-up form. One that could carry a message or a link to a stranger's mailbox is
    left out."""
    name = " ".join(name.split())
    return "" if len(name) > 60 or re.search(r"[:/\\@<>]|\w\.\w|www", name, re.I) else name


@dataclass(frozen=True)
class Mailer:
    host: str = ""
    port: int = 587
    user: str = ""
    password: str = field(default="", repr=False)
    sender: str = ""
    public_url: str = ""  # where the console is: links in e-mails never come from a request header

    @property
    def on(self) -> bool:
        return bool(self.host and self.sender and self.public_url)

    def link(self, token: str) -> str:
        """After the # sign, so that the link never appears in a server log."""
        return f"{self.public_url}/link#{token}"

    def send(self, kind: Kind, to: str, name: str, *, language: Language = "en", token: str = "",
             organization: str = "") -> bool:
        """True when the mail server took it. A failure is logged without the address."""
        if not self.on:
            return False
        subject, body = TEXTS[language][kind]
        words = {"name": " " + known if (known := plain_name(name)) else "",
                 "organization": plain_name(organization) or "AgentReady",
                 "link": self.link(token) if token else f"{self.public_url}/login"}
        message = EmailMessage()
        message["Subject"] = subject.format(**words)
        message["From"] = formataddr(("AgentReady", self.sender))
        message["To"] = to
        message["Auto-Submitted"] = "auto-generated"
        message.set_content(body.format(**words) + "\n\nAgentReady\n")
        return self._deliver(message, kind)

    def answer(self, to: str, shop: str, subject: str, text: str, answer_to: str) -> bool:
        """A person's answer to a customer. When the customer writes back, it goes to that person."""
        if not self.on:
            return False
        subject = " ".join(subject.split())
        message = EmailMessage()
        message["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
        message["From"] = formataddr((" ".join(shop.split()), self.sender))
        message["To"] = to
        message["Reply-To"] = answer_to
        message.set_content(text + "\n")
        return self._deliver(message, "answer")

    def _deliver(self, message: EmailMessage, kind: str) -> bool:
        message["Message-ID"] = make_msgid(domain=self.sender.rpartition("@")[2])
        try:
            secure = ssl.create_default_context()
            if self.port == 465:
                server: smtplib.SMTP = smtplib.SMTP_SSL(self.host, self.port, timeout=15, context=secure)
            else:
                server = smtplib.SMTP(self.host, self.port, timeout=15)
            with server:
                if self.port not in (25, 465):
                    server.starttls(context=secure)
                if self.user:
                    server.login(self.user, self.password)
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as exc:
            LOG.warning("E-mail %s was not sent: %s", kind, type(exc).__name__)
            return False
        return True
