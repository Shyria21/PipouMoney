"""Lecture de l'ancien classeur Excel (un onglet par année + « Comparatif »).

Les onglets annuels font foi pour les montants, les secteurs et les frais.
Le comparatif sert à savoir qui est qui d'une année sur l'autre : une ligne = un client.
"""
import re
import unicodedata
from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache

import openpyxl

SECTEUR_INCONNU = "Autre"


def est_nombre(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def propre(nom):
    """Nom affiché : sans les marques (2), © et espaces en trop."""
    nom = re.sub(r"\(\s*[\dcC]*\s*\)|©", " ", str(nom))
    return re.sub(r"\s+", " ", nom).strip(" -")


@lru_cache(None)
def cle(nom):
    s = unicodedata.normalize("NFD", propre(nom).upper())
    s = "".join(c for c in s if not unicodedata.combining(c))
    s = re.sub(r"\s*\bD'\s*|(?<=\w)D'\s*", "D", s)  # « VAL D'OR », « VALD'OR » et « VALDOR » : même nom
    return re.sub(r"[^A-Z0-9]+", " ", s).strip()


@lru_cache(None)
def ressemblance(a, b):
    """0 à 1. Le premier mot (nom de famille) pèse le plus."""
    a, b = cle(a), cle(b)
    if not a or not b:
        return 1.0 if a == b else 0.0
    if a == b:
        return 1.0
    ta, tb = a.split(), b.split()
    fam = SequenceMatcher(None, ta[0], tb[0]).ratio()
    if fam < 0.8:
        # « Ami DUPONT », « DURAND » / « MARTIN DURAND »
        # (le mot commun doit être un nom de famille, pas un prénom comme « Jean »)
        communs = [m for m in set(ta) & set(tb) if len(m) > 3 and m in (ta[0], tb[0])]
        return 0.6 if communs else 0.0
    ra, rb = ta[1:], tb[1:]
    if not ra or not rb:
        return 0.75 * fam
    reste = 0.0
    for x in ra:
        for y in rb:
            if x == y:
                r = 1.0
            elif x.isdigit() or y.isdigit():
                r = 0.0
            elif len(x) == 1 or len(y) == 1 or x.startswith(y) or y.startswith(x):
                r = 0.85 if x[0] == y[0] else 0.0
            else:
                r = SequenceMatcher(None, x, y).ratio()
                r = r if r > 0.7 else 0.0
            reste = max(reste, r)
    return fam * (0.5 + 0.5 * reste)


def lire_annee(ws):
    """-> (lignes [(secteur, nom, montant|None)], frais [(libellé, coût)], total écrit)"""
    lignes, frais, total = [], [], None
    apres_total = False
    for r in ws.iter_rows(max_col=3, values_only=True):
        a, b, c = (list(r) + [None] * 3)[:3]
        texte_b = str(b).strip() if b is not None else ""
        if a is not None and texte_b and not apres_total:
            lignes.append((str(a).strip(), texte_b, float(c) if est_nombre(c) else None))
        elif est_nombre(c) and (not texte_b or texte_b.lower().startswith("total")):
            if total is None:
                total = float(c)
            apres_total = True
        elif est_nombre(c) and texte_b:
            frais.append((texte_b, -float(c)))
    return lignes, frais, total


def lire_comparatif(ws):
    """-> [{annee: (nom, montant)}], une entrée par ligne qui porte un vrai nom."""
    colonnes = {}
    for cell in ws[1]:
        if est_nombre(cell.value) and 1990 < cell.value < 2100:
            colonnes[int(cell.value)] = cell.column - 1
    rangs = []
    for r in ws.iter_rows(min_row=2, values_only=True):
        rang = {}
        for an, c in colonnes.items():
            nom = r[c] if c < len(r) else None
            val = r[c + 1] if c + 1 < len(r) else None
            nom = str(nom).strip() if nom is not None else ""
            if nom.lower().startswith("total"):
                rang = None
                break
            if nom and nom not in ("X", "-", "+"):
                rang[an] = (nom, float(val) if est_nombre(val) else 0.0)
        if rang is None:
            break
        if rang:
            rangs.append(rang)
    return rangs


def jolie_casse(nom):
    if nom != nom.upper():
        return nom
    mots = nom.split(" ")
    return " ".join([mots[0]] + [m if any(c.isdigit() for c in m) else m.title() for m in mots[1:]])


def nom_secteur(s):
    s = str(s).strip().upper()
    return SECTEUR_INCONNU if s in ("", "-", "?") else (s if s.startswith("PDC") else s.title())


def lire_classeur(chemin):
    wb = openpyxl.load_workbook(chemin, data_only=True)
    annees = {}
    for ws in wb.worksheets:
        t = ws.title.strip()
        if re.fullmatch(r"(19|20)\d\d", t):
            annees[int(t)] = lire_annee(ws)
    if not annees:
        raise ValueError("Aucun onglet nommé par une année (2019, 2020…) dans ce fichier.")
    comp = next((w for w in wb.worksheets if w.title.strip().lower().startswith("compar")), None)
    rangs = lire_comparatif(comp) if comp is not None else []

    clients = [{"rang": r, "dons": {}} for r in rangs]
    journal = []

    # Secteur probable de chaque client, d'après les correspondances sans ambiguïté.
    for cl in clients:
        votes = Counter()
        for an, (n, m) in cl["rang"].items():
            exacts = [l for l in annees.get(an, ([],))[0] if cle(l[1]) == cle(n)]
            if len(exacts) == 1 and (exacts[0][2] or 0) == m:
                votes[nom_secteur(exacts[0][0])] += 1
        cl["secteur"] = votes.most_common(1)[0][0] if votes else None

    # Années dont la colonne secteur ne correspond plus aux noms (triée à part dans Excel).
    decales = set()
    for an, (lignes, _, _) in annees.items():
        ok = ko = 0
        for cl in clients:
            if cl["secteur"] and an in cl["rang"]:
                exacts = [l for l in lignes if cle(l[1]) == cle(cl["rang"][an][0])]
                if len(exacts) == 1:
                    if nom_secteur(exacts[0][0]) == cl["secteur"]:
                        ok += 1
                    else:
                        ko += 1
        if ko > (ok + ko) * 0.25:
            decales.add(an)

    def bonus(sect, cl, an):
        if an in decales or not cl.get("secteur"):
            return 0
        return 0.1 if cl["secteur"] == nom_secteur(sect) else -0.45

    for an in sorted(annees):
        lignes = annees[an][0]
        pris_l, pris_c = set(), set()
        # 1) même année : nom et montant du comparatif contre ceux de l'onglet
        paires = []
        for i, (sect, nom, mt) in enumerate(lignes):
            for j, cl in enumerate(clients):
                if an not in cl["rang"]:
                    continue
                n2, m2 = cl["rang"][an]
                if not m2 and mt:
                    continue
                s = ressemblance(nom, n2)
                if nom == "?" and n2 == "?":
                    s = 1.0
                if s >= 0.55:
                    paires.append((s + (0.3 if (mt or 0) == m2 else 0) + bonus(sect, cl, an), i, j))
        for s, i, j in sorted(paires, key=lambda p: (-p[0], p[1], p[2])):
            if i not in pris_l and j not in pris_c:
                pris_l.add(i)
                pris_c.add(j)
                clients[j]["dons"][an] = lignes[i]
                if s < 1.0:
                    journal.append((an, "rapproché", lignes[i][1], clients[j]["rang"][an][0], lignes[i][2]))
        # 1 bis) même famille et même montant la même année : le comparatif les réunit
        #        (ex. DUPONT Jeanne dans l'onglet, DUPONT Paul dans le comparatif)
        paires = []
        for i, (sect, nom, mt) in enumerate(lignes):
            if i in pris_l or not mt:
                continue
            famille = [m for m in cle(nom).split() if len(m) > 3][:1]
            for j, cl in enumerate(clients):
                if j in pris_c or an not in cl["rang"] or cl["rang"][an][1] != mt:
                    continue
                noms = " ".join(cle(n) for n, _ in cl["rang"].values()).split()
                if famille and famille[0] in noms:
                    direct = 0.5 if famille[0] in cle(cl["rang"][an][0]).split() else 0
                    paires.append((direct + bonus(sect, cl, an) + ressemblance(nom, cl["rang"][an][0]) / 10, i, j))
        for s, i, j in sorted(paires, key=lambda p: (-p[0], p[1], p[2])):
            if i not in pris_l and j not in pris_c:
                pris_l.add(i)
                pris_c.add(j)
                clients[j]["dons"][an] = lignes[i]
                journal.append((an, "même famille", lignes[i][1], clients[j]["rang"][an][0], lignes[i][2]))
        # 2) reste : un client connu sous ce nom une autre année
        paires = []
        for i, (sect, nom, mt) in enumerate(lignes):
            if i in pris_l:
                continue
            for j, cl in enumerate(clients):
                if j in pris_c:
                    continue
                noms = [n for n, _ in cl["rang"].values()] + [d[1] for d in cl["dons"].values()]
                s = max((ressemblance(nom, n) for n in noms), default=0)
                meme_sect = cl.get("secteur") in (None, nom_secteur(sect))
                if s >= 0.99 or (s >= 0.9 and meme_sect):
                    paires.append((s, i, j))
        for s, i, j in sorted(paires, key=lambda p: (-p[0], p[1], p[2])):
            if i not in pris_l and j not in pris_c:
                pris_l.add(i)
                pris_c.add(j)
                clients[j]["dons"][an] = lignes[i]
                journal.append((an, "autre année", lignes[i][1], "", lignes[i][2]))
        # 3) sinon : nouveau client, rien n'est perdu
        for i, l in enumerate(lignes):
            if i not in pris_l:
                clients.append({"rang": {}, "dons": {an: l}, "secteur": nom_secteur(l[0])})
                journal.append((an, "nouveau", l[1], "", l[2]))
        for j, cl in enumerate(clients):
            if an in cl["rang"] and cl["rang"][an][1] and an not in cl["dons"]:
                journal.append((an, "comparatif seul", "", cl["rang"][an][0], cl["rang"][an][1]))

    # Une année où les secteurs contredisent massivement les autres années est décalée : on l'ignore.
    suspects = set()
    for an in annees:
        ok = ko = 0
        for cl in clients:
            if an not in cl["dons"]:
                continue
            autres = [nom_secteur(d[0]) for a, d in cl["dons"].items() if a != an]
            if autres:
                ref = Counter(autres).most_common(1)[0][0]
                if ref == nom_secteur(cl["dons"][an][0]):
                    ok += 1
                else:
                    ko += 1
        if ko > (ok + ko) * 0.25:
            suspects.add(an)

    derniere = max(annees)
    sortie = []
    for cl in clients:
        if not cl["dons"]:
            continue
        ans = sorted(cl["dons"], reverse=True)
        noms = []
        for a in ans:
            if a in cl["rang"] and cl["rang"][a][1]:
                noms.append(propre(cl["rang"][a][0]))
        noms += [jolie_casse(propre(cl["dons"][a][1])) for a in ans]
        noms = [n for n in noms if n] or ["?"]
        nom = noms[0]
        if len(nom.split()) == 1:
            nom = next((n for n in noms if len(n.split()) > 1 and cle(n).split()[:1] == cle(nom).split()[:1]), nom)
        if nom == "?":
            nom = "Inconnu"
        sects = [(a, nom_secteur(cl["dons"][a][0])) for a in ans]
        fiables = [s for a, s in sects if a not in suspects and s != SECTEUR_INCONNU]
        sect = Counter(fiables[:3]).most_common(1)[0][0] if fiables else (
            SECTEUR_INCONNU if any(a not in suspects for a, _ in sects) else sects[0][1])
        dons = {a: {"montant": d[2], "libelle": d[1]} for a, d in cl["dons"].items()}
        actif = any((d["montant"] or 0) > 0 or a == derniere for a, d in dons.items() if a > derniere - 3)
        sortie.append({"nom": nom, "secteur": sect, "actif": actif, "dons": dons})

    return {
        "clients": sortie,
        "annees": {a: {"frais": v[1], "total_ecrit": v[2],
                       "total": round(sum(l[2] or 0 for l in v[0]), 2),
                       "nb": sum(1 for l in v[0] if l[2])} for a, v in annees.items()},
        "secteurs_douteux": sorted(suspects),
        "journal": journal,
    }
