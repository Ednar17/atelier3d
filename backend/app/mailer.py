"""Envoi d'e-mails en texte brut par SMTP. Désactivé proprement si rien n'est configuré.

Les paramètres viennent de l'environnement (.env) : aucun secret dans le dépôt.
"""
import smtplib
import ssl
from collections.abc import Callable
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

from .settings import Settings


class Mailer:
    def __init__(self, settings: Settings, smtp: Callable[..., smtplib.SMTP] = smtplib.SMTP,
                 smtp_ssl: Callable[..., smtplib.SMTP] = smtplib.SMTP_SSL):
        self.settings, self._smtp, self._smtp_ssl = settings, smtp, smtp_ssl

    @property
    def enabled(self) -> bool:
        return bool(self.settings.smtp_host and self.settings.smtp_from)

    def send(self, to: str, subject: str, body: str) -> None:
        """Envoie un message. Lève une exception en cas d'échec (l'appelant la journalise)."""
        s = self.settings
        message = EmailMessage()
        # EmailMessage refuse tout retour à la ligne dans un en-tête : pas d'injection possible.
        message["From"] = s.smtp_from
        message["To"] = to
        message["Subject"] = subject
        message["Date"] = formatdate(localtime=False)
        message["Message-ID"] = make_msgid(domain=s.smtp_from.rsplit("@", 1)[-1])
        message.set_content(body, charset="utf-8")
        context = ssl.create_default_context()
        if s.smtp_security == "ssl":
            client = self._smtp_ssl(s.smtp_host, s.smtp_port, timeout=15, context=context)
        else:
            client = self._smtp(s.smtp_host, s.smtp_port, timeout=15)
        with client:
            if s.smtp_security == "starttls":
                client.starttls(context=context)
            if s.smtp_user:
                client.login(s.smtp_user, s.smtp_password)
            client.send_message(message)
