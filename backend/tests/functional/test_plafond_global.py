"""Y1 : le plafond global d'e-mails (MAIL_LIMIT_PER_HOUR) tient, en série comme en simultané.

Sur une heure glissante, jamais plus de MAIL_LIMIT_PER_HOUR confirmations ne partent. La place est réservée sous
le verrou AVANT l'envoi et rendue si l'envoi échoue ; le verrou n'est jamais tenu pendant l'envoi.

Les fils sont réels et envoient en même temps : le faux SMTP retient chaque envoi derrière une porte, ouverte
seulement quand tous les fils ont décidé (envoi en cours ou refus). Aucun envoi ne finit avant que tous aient
décidé : le résultat ne dépend pas de l'ordonnancement."""
import threading
import time

import pytest
from sqlalchemy.orm import Session, sessionmaker

from app import tracking
from app.models import Order
from app.security import RateLimiter
from tests.conftest import make_client
from tests.functional.test_tracking import FakeMailer, events, order_for

DELAI = 10          # secondes : au-delà, un fil est considéré comme bloqué


class SmtpRetenu(FakeMailer):
    """Faux SMTP : chaque envoi attend que la porte s'ouvre. Compte les envois en cours et leur maximum."""

    def __init__(self, erreurs=()):
        super().__init__()
        self.porte, self.verrou = threading.Event(), threading.Lock()
        self.en_cours = self.pic = 0
        self.erreurs = set(erreurs)

    def send(self, to, subject, body):
        with self.verrou:
            self.en_cours += 1
            self.pic = max(self.pic, self.en_cours)
        try:
            assert self.porte.wait(DELAI), "porte jamais ouverte"
            if to in self.erreurs:
                raise ConnectionRefusedError("injoignable")
            super().send(to, subject, body)
        finally:
            with self.verrou:
                self.en_cours -= 1


@pytest.fixture
def boutique(tmp_path, product_item):
    """N commandes dans une base fichier (une connexion par fil), confirmations remises à « non traitées »."""
    client = make_client(database_url=f"sqlite:///{tmp_path / 'y1.db'}", mail_limit_per_hour=1000,
                         order_limit_per_minute=100, order_limit_per_hour=100)
    client.app.state.mailer = FakeMailer()
    engine = client.app.state.engine

    def commandes(n, debut=0):
        placed = [order_for(client, f"c{i:02d}@exemple.fr", product_item).json() for i in range(debut, debut + n)]
        ids = []
        with Session(engine) as s:
            for p in placed:
                event = s.get(Order, p["id"]).events[0]
                event.email_status = ""
                ids.append(event.id)
            s.commit()
        return placed, ids

    yield client, sessionmaker(engine), commandes
    engine.dispose()


def lancer(factory, mailer, ids, budget):
    return [threading.Thread(target=tracking.notify, args=(factory, mailer, i, "http://test/", budget), daemon=True)
            for i in ids]


def attendre(condition, message):
    fin = time.monotonic() + DELAI
    while not condition():
        assert time.monotonic() < fin, message
        time.sleep(0.005)


def finir(fils):
    for f in fils:
        f.join(DELAI)
    assert not any(f.is_alive() for f in fils), "un envoi est resté bloqué"


def statuts(client, placed):
    return [events(client, p["id"])[0][1] for p in placed]


def test_douze_confirmations_simultanees_plafond_3_exactement_3_partent(boutique):
    client, factory, commandes = boutique
    placed, ids = commandes(12)
    mailer, budget = SmtpRetenu(), RateLimiter(3, window_seconds=3600)
    fils = lancer(factory, mailer, ids, budget)
    for f in fils:
        f.start()
    # Chaque fil a décidé : soit il est dans l'envoi (retenu), soit il a fini (refusé). Les refusés finissent
    # PENDANT que les envois sont en cours : le verrou du plafond n'est pas tenu pendant l'envoi.
    attendre(lambda: mailer.en_cours + sum(not f.is_alive() for f in fils) == 12, "fils bloqués avant l'envoi")
    assert mailer.en_cours == 3, f"{mailer.en_cours} envois lancés pour un plafond de 3"
    mailer.porte.set()
    finir(fils)
    assert len(mailer.sent) == 3 and mailer.pic == 3          # les 3 sont partis en même temps
    assert sorted(statuts(client, placed)) == ["failed"] * 9 + ["sent"] * 3


def test_serie_cote_client_les_envois_lents_se_chevauchent_5_pour_3(boutique):
    """Pourquoi « 5 pour 3 en série » : avec le vrai serveur, la réponse part AVANT la tâche d'envoi (tâche de fond).
    Le client passe sa commande suivante pendant que le SMTP envoie encore la précédente : les commandes sont en
    série, les envois se chevauchent. Ici chaque envoi commence quand le précédent est en cours."""
    client, factory, commandes = boutique
    placed, ids = commandes(5)
    mailer, budget = SmtpRetenu(), RateLimiter(3, window_seconds=3600)
    fils = lancer(factory, mailer, ids, budget)
    for n, f in enumerate(fils, start=1):
        f.start()
        attendre(lambda n=n: mailer.en_cours + sum(not g.is_alive() for g in fils[:n]) == n, "fil bloqué")
    assert mailer.en_cours == 3
    mailer.porte.set()
    finir(fils)
    assert sorted(to for to, _, _ in mailer.sent) == ["c00@exemple.fr", "c01@exemple.fr", "c02@exemple.fr"]
    assert statuts(client, placed) == ["sent"] * 3 + ["failed"] * 2


def test_en_serie_3_partent_puis_plus_aucune(boutique):
    client, factory, commandes = boutique
    placed, ids = commandes(6)
    mailer, budget = FakeMailer(), RateLimiter(3, window_seconds=3600)
    for i in ids:
        tracking.notify(factory, mailer, i, "http://test/", budget)
    assert len(mailer.sent) == 3
    assert statuts(client, placed) == ["sent"] * 3 + ["failed"] * 3


def test_un_envoi_en_echec_rend_sa_place_et_la_suivante_part(boutique):
    """Simultané : 2 des 3 places tombent sur un SMTP en échec ; elles sont rendues, 2 autres confirmations partent."""
    client, factory, commandes = boutique
    placed, ids = commandes(3)
    mailer, budget = SmtpRetenu(erreurs={"c00@exemple.fr", "c01@exemple.fr"}), RateLimiter(3, window_seconds=3600)
    fils = lancer(factory, mailer, ids, budget)
    for f in fils:
        f.start()
    attendre(lambda: mailer.en_cours == 3, "envois non lancés")
    mailer.porte.set()
    finir(fils)
    assert statuts(client, placed) == ["failed", "failed", "sent"]
    suite, ids = commandes(3, debut=3)
    for i in ids:
        tracking.notify(factory, mailer, i, "http://test/", budget)
    assert statuts(client, suite) == ["sent", "sent", "failed"]       # 2 places rendues, puis le plafond
    assert len(mailer.sent) == 3


def test_echec_en_serie_rend_la_place(boutique):
    client, factory, commandes = boutique
    placed, ids = commandes(3)
    mailer = SmtpRetenu(erreurs={"c00@exemple.fr"})
    mailer.porte.set()
    budget = RateLimiter(1, window_seconds=3600)
    for i in ids:
        tracking.notify(factory, mailer, i, "http://test/", budget)
    assert statuts(client, placed) == ["failed", "sent", "failed"]


class SessionQuiCasse:
    """Fabrique de sessions dont la validation échoue : l'écriture en base du résultat ne se fait pas."""

    def __init__(self, factory):
        self.factory = factory

    def __call__(self):
        session = self.factory()

        def casse():
            raise RuntimeError("base indisponible")

        session.commit = casse
        return session


def test_ecriture_en_base_en_echec_apres_un_envoi_rate_rend_la_place(boutique, caplog):
    client, factory, commandes = boutique
    placed, ids = commandes(2)
    budget = RateLimiter(1, window_seconds=3600)
    tracking.notify(SessionQuiCasse(factory), FakeMailer(fail=True), ids[0], "http://test/", budget)
    assert "impossible de noter" in caplog.text
    assert budget.allow("tous")                                      # la place a été rendue


def test_ecriture_en_base_en_echec_apres_un_envoi_parti_garde_la_place(boutique):
    """L'e-mail est parti : il compte, même si son résultat n'a pas pu être noté (jamais plus de N envois)."""
    client, factory, commandes = boutique
    placed, ids = commandes(1)
    mailer, budget = FakeMailer(), RateLimiter(1, window_seconds=3600)
    tracking.notify(SessionQuiCasse(factory), mailer, ids[0], "http://test/", budget)
    assert len(mailer.sent) == 1
    assert not budget.allow("tous")


def test_reserver_et_rendre_une_place():
    budget = RateLimiter(2, window_seconds=3600)
    a = budget.reserve("tous")
    b = budget.reserve("tous")
    assert a is not None and b is not None and budget.reserve("tous") is None
    budget.release("tous", a)
    assert budget.reserve("tous") is not None and budget.reserve("tous") is None
    budget.release("tous", -1.0)                     # place inconnue (déjà expirée) : rien ne change
    budget.release("autre", b)
    assert budget.reserve("tous") is None
