"""Le journal : on y ajoute, on n'y modifie rien, on n'y efface rien, et toute altération se voit."""
import sqlite3

import pytest

from appli.journal import Journal
from conftest import proposition


def remplir(j: Journal):
    for i in range(3):
        p = proposition(id_=f"2026010{i + 1}-AAA-T", cree=f"2026-01-0{i + 1}T08:00:00Z", expire=f"2026-01-0{i + 1}T14:00:00Z")
        j.creer(p)
        j.evenement(p["id"], "entree", f"2026-01-0{i + 1}T10:00:00Z", {"prix": 100.0, "prevu": 100.0, "glissement_r": 0.0, "immediate": False})
        j.evenement(p["id"], "sortie", f"2026-01-0{i + 1}T16:00:00Z", {"motif": "stop", "prix": 90.0, "gap": False, "meme_bougie": False,
                                                                     "r_brut": -1.0, "frais_r": 0.02, "r_net": -1.02, "bougies": []})
    j.message({"id": "m-1", "type": "new", "cree_le": "2026-01-01T08:00:00Z", "titre": "t", "corps": "c"})


def test_modification_et_suppression_refusees(journal):
    remplir(journal)
    with pytest.raises(sqlite3.DatabaseError):
        journal.bd.execute("UPDATE registre SET donnees = '{}' WHERE seq = 1")
    with pytest.raises(sqlite3.DatabaseError):
        journal.bd.execute("DELETE FROM registre WHERE seq = 1")
    assert journal.verifier()[0]


def test_chaine_d_empreintes_detecte_une_alteration(journal):
    remplir(journal)
    ok, n, erreur = journal.verifier()
    assert ok and n == 10 and erreur is None
    # quelqu'un contourne les déclencheurs en accédant directement au fichier
    journal.bd.execute("DROP TRIGGER registre_ajout_seul_maj")
    journal.bd.execute("UPDATE registre SET donnees = replace(donnees, '-1.02', '2.5') WHERE seq = 6")
    ok, n, erreur = journal.verifier()
    assert not ok and "6" in erreur


def test_ligne_retiree_au_milieu_detectee(journal):
    remplir(journal)
    journal.bd.execute("DROP TRIGGER registre_ajout_seul_suppr")
    journal.bd.execute("DELETE FROM registre WHERE seq = 4")
    assert not journal.verifier()[0]


def test_ligne_retiree_a_la_fin_se_voit_a_l_empreinte_de_tete(tmp_path):
    chemin = str(tmp_path / "j.db")
    j = Journal(chemin)
    remplir(j)
    tete = j.tete
    j.bd.execute("DROP TRIGGER registre_ajout_seul_suppr")
    j.bd.execute("DELETE FROM registre WHERE seq = (SELECT MAX(seq) FROM registre)")
    j.bd.commit()
    j.fermer()
    j2 = Journal(chemin)
    assert j2.verifier()[0]  # la chaîne restante est cohérente...
    assert j2.tete != tete  # ... mais l'empreinte de tête, ancrée ailleurs, ne correspond plus
    j2.fermer()


def test_relecture_donne_le_meme_etat(tmp_path):
    chemin = str(tmp_path / "j.db")
    j = Journal(chemin)
    remplir(j)
    avant = (j.propositions, j.etats, j.evenements, j.messages, list(j.vivants), j.clos, j.tete)
    j.fermer()
    j2 = Journal(chemin)
    assert (j2.propositions, j2.etats, j2.evenements, j2.messages, list(j2.vivants), j2.clos, j2.tete) == avant
    assert j2.verifier()[0]
    j2.fermer()


def test_proposition_deja_enregistree_refusee(journal):
    p = proposition()
    journal.creer(p)
    with pytest.raises(ValueError):
        journal.creer(p)


def test_message_idempotent(journal):
    m = {"id": "m-x", "type": "new", "cree_le": "2026-01-01T08:00:00Z"}
    assert journal.message(m) is True
    assert journal.message(m) is False
    assert len(journal.messages) == 1


def test_les_donnees_de_l_utilisateur_restent_modifiables(journal):
    journal.suivre("client-1", "t1")
    journal.suivre("client-1", "t2")
    journal.suivre("client-1", "t1", False)
    assert journal.suivis("client-1") == ["t2"]
    journal.sauver_reglages("client-1", {"a": 1})
    journal.sauver_reglages("client-1", {"a": 2})
    assert journal.reglages("client-1") == {"a": 2}


def test_capital_et_repli(journal):
    remplir(journal)  # trois pertes de −1,02 R à 0,25 % de risque
    cap, repli = journal.capital("simulation", "v1.0")
    assert cap == pytest.approx(100 * (1 - 0.0025 * 1.02) ** 3)
    assert repli == pytest.approx(1 - cap / 100)
    e = journal.etat_strategie("simulation", "v1.0")
    assert e["nb_positions"] == 0 and e["risque_ouvert"] == 0 and e["repli"] == pytest.approx(repli)
