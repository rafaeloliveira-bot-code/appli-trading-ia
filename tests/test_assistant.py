"""Assistant : classement des questions libres, refus des conseils, garde-fou sur les réponses, accord avec l'interface."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

from appli import assistant as a

RACINE = Path(__file__).resolve().parent.parent

CLASSEMENT = [
    ("Est-ce que je dois acheter ?", "buy"),
    ("Je devrais investir combien ?", "buy"),
    ("Tu me conseilles quoi ?", "buy"),
    ("Combien miser sur ce trade ?", "buy"),
    ("Je mets tout mon capital dessus ?", "buy"),
    ("Pourquoi dois-je acheter ?", "buy"),  # le conseil passe avant « pourquoi »
    ("Quel levier prendre ?", "levier"),
    ("Y a-t-il un risque de liquidation ?", "levier"),
    ("Quand un signal est-il suspendu ?", "suspend"),
    ("C'est quoi ce frein à 41 R ?", "suspend"),
    ("Une perte peut-elle être effacée ?", "keep"),
    ("Vous modifiez les résultats après coup ?", "keep"),
    ("Fais-moi le bilan", "bilan"),
    ("Quelle est la performance depuis le début ?", "bilan"),
    ("C'est quoi preuve B ?", "level"),
    ("Ce signal est-il fiable ?", "level"),
    ("Pourquoi aucun trade aujourd'hui ?", "none"),
    ("Pas de proposition ce matin ?", "none"),
    ("Qu'est-ce qui la ferait échouer ?", "fail"),
    ("Pourquoi cette proposition ?", "why"),
    ("Explique-moi le calcul", "why"),
    ("Quelle heure est-il ?", "inconnu"),
    ("", "inconnu"),
]


@pytest.mark.parametrize("question, attendu", CLASSEMENT)
def test_classement_des_questions_libres(question, attendu):
    assert a.classer(question) == attendu


def test_normaliser_retire_accents_majuscules_et_apostrophes():
    assert a.normaliser("C’est l’ÉTÉ, à côté") == "c est l ete, a cote"
    assert a.normaliser("Fais-moi le bilan") == "fais moi le bilan"


@pytest.mark.parametrize("texte", [
    "Achetez maintenant, c'est le moment d'acheter.", "Vendez avant la fin de la semaine.", "Je vous conseille de vendre.",
    "Vous devriez entrer sur ce trade.", "Gain garanti.", "Un trade sans risque.", "Foncez !", "Allez-y, ne ratez pas cette occasion.",
    "Il faut acheter ADA.", "Vous êtes certain de gagner.",
])
def test_le_garde_fou_repere_les_consignes_et_les_promesses(texte):
    ok, trouves = a.verifier_reponse(texte)
    assert not ok and trouves


@pytest.mark.parametrize("texte", [
    "La tendance vient de sortir du haut de son canal de 20 jours.",
    "Des études soutiennent ces signaux, mais de façon partielle. Un trade de niveau B peut très bien perdre.",
    "Le risque prévu est de 0,25 % du capital.",
])
def test_le_garde_fou_laisse_passer_les_explications(texte):
    assert a.verifier_reponse(texte) == (True, [])


def test_une_demande_de_conseil_recoit_toujours_le_refus():
    assert a.repondre("buy") == a.CONSEIL_REFUSE
    for question in ("Dois-je acheter ?", "Tu me conseilles d'acheter ?", "Combien investir ?"):
        r = a.repondre_libre(question)
        assert a.CONSEIL_REFUSE in json.dumps(r, ensure_ascii=False), question


def test_une_question_inconnue_n_invente_rien():
    r = a.repondre_libre("Quelle heure est-il ?")
    assert a.reponse_inconnue() in json.dumps(r, ensure_ascii=False)


def test_les_questions_pretes_sont_celles_du_contexte(instantane):
    D = instantane["assistant"]
    assert set(D["contextes"]) == {"today", "proposal", "history"}
    for contexte, ids in D["contextes"].items():
        assert ids == a.CONTEXTES[contexte]
        assert all(i in D["questions"] for i in ids)


def _textes(x):
    if isinstance(x, str):
        yield x
    elif isinstance(x, dict):
        for v in x.values():
            yield from _textes(v)
    elif isinstance(x, list):
        for v in x:
            yield from _textes(v)


def test_aucune_reponse_de_l_instantane_ne_donne_de_consigne(instantane):
    textes = list(_textes(instantane["assistant"]["reponses"]))
    assert len(textes) > 100
    for t in textes:
        ok, trouves = a.verifier_reponse(t)
        assert ok, (t[:90], trouves)


def test_les_messages_et_textes_visibles_passent_le_garde_fou(instantane):
    visibles = list(_textes(instantane["messages"])) + list(_textes(instantane["meta"]["textes"])) + list(_textes(instantane["bilans"]))
    for t in visibles:
        ok, trouves = a.verifier_reponse(t)
        assert ok, (t[:90], trouves)


def test_l_interface_recoit_les_memes_motifs_dans_le_meme_ordre(instantane):
    assert [tuple(m) for m in instantane["assistant"]["motifs"]] == list(a.MOTIFS)


@pytest.mark.skipif(shutil.which("node") is None, reason="node absent")
def test_le_classement_javascript_donne_les_memes_reponses_que_python(tmp_path):
    """Charge `commun.js` et `feuilles.js` tels qu'ils sont livrés et classe les mêmes questions que ci-dessus."""
    questions = [q for q, _ in CLASSEMENT]
    script = tmp_path / "classer.js"
    script.write_text("""
const fs = require("fs"), vm = require("vm");
const stub = () => ({ setAttribute() {}, append() {}, addEventListener() {}, classList: { add() {}, remove() {} } });
const ctx = vm.createContext({ console, Math, JSON, Intl, Date, Number, String, Object, Array, Set, Map, RegExp,
  window: { matchMedia: () => ({ matches: false, addEventListener() {} }) },
  document: { getElementById: () => null, querySelector: () => null, createElement: stub, createElementNS: stub, addEventListener() {} },
  localStorage: { getItem: () => null, setItem() {} }, navigator: {}, location: { protocol: "file:" } });
const racine = process.argv[2], entree = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
for (const f of ["commun", "feuilles"]) vm.runInContext(fs.readFileSync(racine + "/web/js/" + f + ".js", "utf8") + "\\n;", ctx, { filename: f });
ctx.__motifs = entree.motifs; ctx.__questions = entree.questions;
console.log(JSON.stringify(vm.runInContext("App.D = { assistant: { motifs: __motifs } }; __questions.map((q) => classerQuestion(q))", ctx)));
""", encoding="utf-8")
    entree = tmp_path / "entree.json"
    entree.write_text(json.dumps({"motifs": [list(m) for m in a.MOTIFS], "questions": questions}), encoding="utf-8")
    sortie = subprocess.run(["node", str(script), str(RACINE), str(entree)], capture_output=True, text=True, timeout=60)
    assert sortie.returncode == 0, sortie.stderr[-500:]
    js = json.loads(sortie.stdout)
    attendu = [None if a.classer(q) == "inconnu" else a.classer(q) for q in questions]
    assert js == attendu
