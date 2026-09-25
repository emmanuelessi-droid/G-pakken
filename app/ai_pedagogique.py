# -*- coding: utf-8 -*-
"""Moteur pédagogique hybride pour l'assistant IA (/ai).

Couche « règle + données » qui fonctionne 100 % hors-ligne, avec une branche LLM
optionnelle (endpoint compatible OpenAI) activée uniquement quand
config.AI_PROVIDER + config.AI_API_KEY sont configurés.

Principe : le moteur ne sélectionne et n'envoie QUE le contexte scoped de
l'enfant concerné (classe, compétences, observations récentes) — jamais toute
la base. L'IA propose, l'enseignant décide.
"""

import datetime
import json
import logging

import config
from app.routes.pedagogie import IDE_DOMAINS, NIVEAU_LABELS, NIVEAU_SCORES

log = logging.getLogger(__name__)

# ─── Parcours (petite enfance / préscolaire / primaire / spécialisée) ──────
PETITE_ENFANCE = 'petite_enfance'
PRESCOLAIRE = 'prescolaire'
PRIMAIRE = 'primaire'
SPECIALISE = 'specialise'
AUTRES = 'autres'

PARCOURS_LABELS = {
    PETITE_ENFANCE: 'Petite enfance (crèche / garderie)',
    PRESCOLAIRE: 'Préscolaire (PS / MS / GS)',
    PRIMAIRE: 'Primaire (CP → CM2)',
    SPECIALISE: 'Éducation spécialisée',
    AUTRES: 'Autres',
}

PARCOURS_KEYS = {PETITE_ENFANCE, PRESCOLAIRE, PRIMAIRE, SPECIALISE, AUTRES}


def classify_parcours(class_name):
    """Catégorise un niveau/classe en parcours (mêmes règles que students)."""
    cn = (class_name or '').lower().strip()
    if not cn:
        return AUTRES
    if any(k in cn for k in ('special', 'spécial', 'specialise')):
        return SPECIALISE
    if any(k in cn for k in ('creche', 'crèche', 'nourisson', 'nourrisson', 'baby')):
        return PETITE_ENFANCE
    if 'garderie' in cn:
        return PETITE_ENFANCE
    preco = ('ps', 'ms', 'gs', 'petite section', 'moyenne section', 'grande section')
    if cn in preco or any(cn.startswith(p) for p in ('ps', 'ms', 'gs')):
        return PRESCOLAIRE
    if any(k in cn for k in ('cp', 'ce1', 'ce2', 'cm1', 'cm2', 'ci', 'primaire',
                             'cours preparatoire', 'cours elementaire', 'cours moyen')):
        return PRIMAIRE
    return AUTRES


# ─── Domaines pédagogiques par parcours (gammes d'activités) ───────────────
# Chaque entrée : domaine → [activité] avec objectif/étapes/adaptations.
_ACTIVITIES = {
    PETITE_ENFANCE: {
        "Motricité": [
            {
                "titre": "Le parcours des objets",
                "objectif": "Développer la motricité globale et la coordination",
                "materiel": "Tapis, blocs, cerceaux, balles légères",
                "duree": 20,
                "etapes": ["Découvrir le parcours et nommer chaque objet",
                           "Traverser le parcours en ramper, marcher puis contourner",
                           "Recommencer en transportant un objet sans le faire tomber",
                           "Évaluation : autonomie dans le parcours, équilibre, plaisir"],
                "facile": "Réduire le parcours et accompagner la main de l'enfant",
                "avance": "Ajouter un chronomètre doux ou des consignes en deux étapes",
            },
            {
                "titre": "La pâte à modeler",
                "objectif": "Renforcer la motricité fine (pétrir, rouler, pincer)",
                "materiel": "Pâte à modeler, rouleaux, emporte-pièces",
                "duree": 15,
                "etapes": ["Pétrir la pâte en boule, puis en colombin",
                           "Aplatir et découper avec des emporte-pièces",
                           "Créer librement une forme puis la nommer",
                           "Évaluation : tenue de la pâte, précision du geste"],
                "facile": "Proposer de gros morceaux déjà ramollis",
                "avance": "Former des lettres ou des chiffres en pâte",
            },
        ],
        "Langage": [
            {
                "titre": "Le sac à trésors des mots",
                "objectif": "Enrichir le vocabulaire et la prononciation",
                "materiel": "Petit sac, objets de la classe, imagier",
                "duree": 15,
                "etapes": ["Tirer un objet et le nommer",
                           "Le décrire : couleur, forme, usage",
                           "Replacer l'objet dans une petite phrase",
                           "Évaluation : nombre de mots nouveaux prononcés"],
                "facile": "Imagier en miroir : montrer et répéter",
                "avance": "Inventer une phrase de deux ou trois mots",
            },
            {
                "titre": "Comptine des gestes",
                "objectif": "Associer les mots aux gestes (compréhension)",
                "materiel": "Comptine simple, illustrations",
                "duree": 10,
                "etapes": ["Écouter la comptine en observant les images",
                           "Répéter les gestes associés aux mots",
                           "Réciter ensemble les passages-clés",
                           "Évaluation : geste associé au bon mot"],
                "facile": "Gestes très marqués, ralenti",
                "avance": "L'enfant mime la comptine sans le support",
            },
        ],
        "Éveil sensoriel": [
            {
                "titre": "Le loto des textures",
                "objectif": "Affiner la discrimination tactile",
                "materiel": "Plaques de textures, boîtes surprises",
                "duree": 15,
                "etapes": ["Toucher librement chaque texture",
                           "Associer la texture à son double",
                           "Décrire : doux, rugueux, lisse, froid",
                           "Évaluation : association correcte texture/étiquette"],
                "facile": "Deux textures seulement",
                "avance": "Associer une texture à un objet réel (fourrure → peluche)",
            },
        ],
        "Socialisation": [
            {
                "titre": "À tour de rôle",
                "objectif": "Comprendre l'attente et le partage",
                "materiel": "Jouets partagés, sablier visuel",
                "duree": 10,
                "etapes": ["Présenter la règle : chacun son tour",
                           "Jouer avec le sablier comme repère",
                           "Féliciter l'attente et le partage",
                           "Évaluation : accepte de passer le tour"],
                "facile": "Tours très courts et rapprochés",
                "avance": "L'enfant gère le sablier pour le groupe",
            },
        ],
        "Autonomie": [
            {
                "titre": "Je range seul",
                "objectif": "Acquérir des gestes d'autonomie (ranger, s'habiller)",
                "materiel": "Bacs étiquetés, vêtements faciles",
                "duree": 10,
                "etapes": ["Montrer le rangement illustré",
                           "Accompagner l'enfant dans l'action",
                           "Le laisser terminer seul et valider",
                           "Évaluation : geste réalisé sans aide"],
                "facile": "Un seul objet à ranger",
                "avance": "S'habiller en partie seul (chaussons, gilet)",
            },
        ],
        "Activité artistique": [
            {
                "titre": "Peinture au doigt",
                "objectif": "Explorer la matière et s'exprimer librement",
                "materiel": "Gouache, grandes feuilles, tablier",
                "duree": 20,
                "etapes": ["Découvrir la peinture au doigt",
                           "Créer une trace libre (points, lignes)",
                           "Donner un titre à sa création",
                           "Évaluation : plaisir de création, geste volontaire"],
                "facile": "Un seul geste : les points",
                "avance": "Utiliser plusieurs couleurs et raconter la création",
            },
        ],
    },
    PRESCOLAIRE: {
        "Langage": [
            {
                "titre": "Les marches des syllabes",
                "objectif": "Segmenter les mots en syllabes",
                "materiel": "Images, tapis de marches",
                "duree": 20,
                "etapes": ["Nommer l'image et frapper les syllabes",
                           "Avancer d'une marche par syllabe",
                           "Recomposer le mot en écoutant",
                           "Évaluation : nombre de syllabes correctement frappées"],
                "facile": "Mots à une ou deux syllabes",
                "avance": "Compter les syllabes sans support visuel",
            },
            {
                "titre": "Raconte-moi une histoire",
                "objectif": "S'exprimer clairement et raconter une suite d'événements",
                "materiel": "Marottes, saynètes imagées",
                "duree": 20,
                "etapes": ["Observer la saynète (début, milieu, fin)",
                           "Reconstituer l'ordre des images",
                           "Raconter l'histoire avec ses propres mots",
                           "Évaluation : 3 événements dans l'ordre"],
                "facile": "Deux images seulement",
                "avance": "Inventer une fin différente",
            },
        ],
        "Logique": [
            {
                "titre": "La suite qui se répète",
                "objectif": "Reproduire et prolonger des suites logiques",
                "materiel": "Briques de couleurs, gabarits de suites",
                "duree": 20,
                "etapes": ["Observer une suite : rouge-bleu-rouge-bleu",
                           "La reproduire à côté",
                           "La prolonger et créer sa propre suite",
                           "Évaluation : suite reproduite sans erreur"],
                "facile": "Suites de 2 éléments",
                "avance": "Suites de 3 éléments et codage",
            },
            {
                "titre": "Le tri des formes",
                "objectif": "Classifier par forme, couleur et taille",
                "materiel": "Formes géométriques, bacs étiquetés",
                "duree": 15,
                "etapes": ["Nommer les formes et les couleurs",
                           "Trier selon un critère (forme)",
                           "Trier selon deux critères (forme + taille)",
                           "Évaluation : tri correct selon le critère"],
                "facile": "Deux formes seulement",
                "avance": "Trouver l'intrus dans une série",
            },
        ],
        "Motricité": [
            {
                "titre": "Le tracé au ralenti",
                "objectif": "Contrôler son geste (lignes, courbes, boucles)",
                "materiel": "Ardoises, craies, fiches de tracés",
                "duree": 15,
                "etapes": ["Tracer des lignes verticales puis horizontales",
                           "Suivre une ligne pointillée",
                           "Tracer des boucles et des vagues",
                           "Évaluation : tenue du crayon, continuité du trait"],
                "facile": "Trait large avec le doigt d'abord",
                "avance": "Tracer dans des couloirs de plus en plus fins",
            },
        ],
        "Éveil": [
            {
                "titre": "Le célestin des ombres",
                "objectif": "Éveiller l'observation et le raisonnement",
                "materiel": "Objets, lampe, silhouettes",
                "duree": 15,
                "etapes": ["Observer les ombres portées",
                           "Associer objet → silhouette",
                           "Devinette : quelle ombre est-ce ?",
                           "Évaluation : associations correctes"],
                "facile": "Deux objets très différents",
                "avance": "Manipuler l'objet pour faire varier l'ombre",
            },
        ],
        "Créativité": [
            {
                "titre": "Le collage de saison",
                "objectif": "Composer et exprimer des idées",
                "materiel": "Papiers de couleurs, colle, ciseaux",
                "duree": 25,
                "etapes": ["Choisir les matériaux et les organisera",
                           "Composer la scène librement",
                           "Raconter sa création",
                           "Évaluation : intention de création exprimée"],
                "facile": "Formes prédécoupées",
                "avance": "Ajouter une légende écrite",
            },
        ],
        "Vie sociale": [
            {
                "titre": "Le conseil de classe des petits",
                "objectif": "Écouter les autres et exprimer son avis",
                "materiel": "Bâton de parole, images de situations",
                "duree": 15,
                "etapes": ["Présenter la règle du bâton de parole",
                           "Chacun exprime son avis à tour de rôle",
                           "Décider ensemble d'une règle de vie",
                           "Évaluation : écoute et tour de rôle respectés"],
                "facile": "Répondre par oui/non",
                "avance": "Justifier son avis par une phrase",
            },
        ],
    },
    PRIMAIRE: {
        "Français": [
            {
                "titre": "La chasse aux phrases",
                "objectif": "Lire et comprendre une phrase courte",
                "materiel": "Cartes de phrases, images",
                "duree": 20,
                "etapes": ["Lire la phrase à voix haute",
                           "Associer la phrase à l'image",
                           "Répondre à une question de compréhension",
                           "Évaluation : lecture + compréhension correctes"],
                "facile": "Phrases très courtes avec mots fréquents",
                "avance": "Reformuler la phrase avec ses propres mots",
            },
            {
                "titre": "Le loto des sons",
                "objectif": "Reconnaître et différencier les sons des lettres",
                "materiel": "Lotos de sons, images",
                "duree": 20,
                "etapes": ["Nommer l'image et isoler le son initial",
                           "Placer l'image sur le bon son",
                           "Trouver un mot avec le même son",
                           "Évaluation : discrimination correcte des sons"],
                "facile": "Deux sons très différents (a / s)",
                "avance": "Sons proches (o / ou) différenciés",
            },
        ],
        "Écriture": [
            {
                "titre": "La dictée muette",
                "objectif": "Orthographier de façon approchée",
                "materiel": "Images, ardoises, lettres mobiles",
                "duree": 20,
                "etapes": ["Poser l'image",
                           "Écrire le mot avec des lettres mobiles",
                           "Comparer avec le mot modèle",
                           "Évaluation : lettres correctement placées"],
                "facile": "Mots de 3 lettres",
                "avance": "Écrire en cursive sans modèle",
            },
        ],
        "Mathématiques": [
            {
                "titre": "La boîte à problèmes",
                "objectif": "Résoudre un problème simple (addition / retrait)",
                "materiel": "Jetons, boîtes, énoncés illustrés",
                "duree": 25,
                "etapes": ["Lire l'énoncé illustré",
                           "Matérialiser la situation avec des jetons",
                           "Écrire l'opération et calculer",
                           "Évaluation : stratégie + résultat corrects"],
                "facile": "Nombres jusqu'à 10",
                "avance": "Problèmes à deux étapes",
            },
            {
                "titre": "Le défi des nombres",
                "objectif": "Compter, comparer et ordonner les nombres",
                "materiel": "Cartes-nombres, matériel de numération",
                "duree": 20,
                "etapes": ["Lire les nombres affichés",
                           "Les ranger du plus petit au plus grand",
                           "Comparer deux nombres avec < = >",
                           "Évaluation : ordre et comparaison corrects"],
                "facile": "Jusqu'à 20",
                "avance": "Jusqu'à 100 avec dizaines",
            },
        ],
        "Logique": [
            {
                "titre": "Les énigmes des indices",
                "objectif": "Déduire à partir d'indices (logique)",
                "materiel": "Cartes-indices, tableaux de déduction",
                "duree": 25,
                "etapes": ["Lire les indices un à un",
                           "Éliminer au fur et à mesure",
                           "Valider avec la solution",
                           "Évaluation : déduction menée avec ou sans aide"],
                "facile": "Deux personnages, deux indices",
                "avance": "Trois à quatre personnages",
            },
        ],
        "Découverte du monde": [
            {
                "titre": "Le calendrier vivant",
                "objectif": "Se repérer dans le temps (jours, mois, saisons)",
                "materiel": "Calendrier mural, étiquettes",
                "duree": 15,
                "etapes": ["Repérer la date du jour",
                           "Retrouver hier et demain",
                           "Associer le mois à la saison",
                           "Évaluation : repères temporels justes"],
                "facile": "Juste aujourd'hui",
                "avance": "Anticiper l'événement de la semaine",
            },
        ],
        "Anglais": [
            {
                "titre": "Loto des mots anglais",
                "objectif": "Associer un mot anglais à son image",
                "materiel": "Plans de loto anglais, images",
                "duree": 15,
                "etapes": ["Écouter le mot anglais",
                           "Poser l'image correspondante",
                           "Répéter le mot",
                           "Évaluation : association correcte"],
                "facile": "5 mots très fréquents",
                "avance": "Phrase courte (It is a …)",
            },
        ],
    },
    SPECIALISE: {
        "Objectifs individuels": [
            {
                "titre": "Le rituel sécurisant",
                "objectif": "Installer un cadre prévisible et rassurant",
                "materiel": "Pictogrammes, objet de transition",
                "duree": 15,
                "etapes": ["Montrer le pictogramme de l'activité",
                           "Accompagner l'enfant pas à pas",
                           "Célébrer chaque micro-progression",
                           "Évaluation : adaptation scolaire, sans diagnostic"],
                "facile": "Temps très court, proximité de l'adulte",
                "avance": "Enchaîner deux rituels",
            },
            {
                "titre": "L'image en deux temps",
                "objectif": "Favoriser la communication et l'attention conjointe",
                "materiel": "Images simples, photos personnelles",
                "duree": 15,
                "etapes": ["Découvrir une image à la fois",
                           "Pointer et nommer ensemble",
                           "Faire le lien avec un objet réel",
                           "Évaluation : attention conjointe, regard partagé"],
                "facile": "Une image unique répétée",
                "avance": "Choisir entre deux images",
            },
        ],
        "Communication": [
            {
                "titre": "Oui / Non en image",
                "objectif": "Favoriser l'expression du choix",
                "materiel": "Cartes OUI / NON, pictogrammes",
                "duree": 10,
                "etapes": ["Présenter les deux cartes",
                           "Pratiquer avec des situations simples",
                           "Respecter le choix exprimé",
                           "Évaluation : choix exprimé de façon fiable"],
                "facile": "Désignation du regard ou du doigt",
                "avance": "Associer un mot au choix",
            },
        ],
    },
}


def _activity_bank(parcours):
    return _ACTIVITIES.get(parcours, _ACTIVITIES.get(AUTRES, {}))


def _domain_list(parcours):
    """Domaines proposables pour un parcours."""
    if parcours == PETITE_ENFANCE:
        return list(_ACTIVITIES[PETITE_ENFANCE].keys())
    if parcours == PRESCOLAIRE:
        return list(_ACTIVITIES[PRESCOLAIRE].keys())
    if parcours == PRIMAIRE:
        return list(_ACTIVITIES[PRIMAIRE].keys())
    if parcours == SPECIALISE:
        return list(_ACTIVITIES[SPECIALISE].keys())
    return sorted(set().union(*[list(a.keys()) for a in _ACTIVITIES.values()]))


def _pick(seq, key):
    """Sélectionne un élément stable d'une liste (hash du nom du demandeur)."""
    if not seq:
        return None
    if isinstance(key, int):
        return seq[key % len(seq)]
    h = 0
    for ch in str(key):
        h += ord(ch)
    return seq[h % len(seq)]


# ─── Construction du contexte scoped de l'enfant ───────────────────────────
def build_student_context(conn, school_id, student_id):
    """Sélectionne UNIQUEMENT les données utiles pour l'enfant demandé."""
    student = conn.execute(
        "SELECT id, full_name, class_name, birth_date, matricule FROM students "
        "WHERE id = ? AND school_id = ?", (student_id, school_id)).fetchone()
    if not student:
        return None
    parcours = classify_parcours(student['class_name'])

    # Compétences évaluées (IDE) — restreint à l'enfant
    evals = conn.execute(
        "SELECT domain, skill, niveau, eval_date FROM pg_eval_competences "
        "WHERE school_id = ? AND student_id = ? ORDER BY eval_date DESC, id DESC LIMIT 80",
        (school_id, student_id)).fetchall()

    # Suivi individuel récent
    suivi = conn.execute(
        "SELECT suivi_date, forces, difficultes, evolution, observations FROM pg_suivi "
        "WHERE school_id = ? AND student_id = ? ORDER BY suivi_date DESC, id DESC LIMIT 5",
        (school_id, student_id)).fetchall()

    # Notes récentes
    notes = conn.execute(
        "SELECT subject, note, max_note, appreciation, created_at FROM student_notes "
        "WHERE school_id = ? AND student_id = ? ORDER BY created_at DESC, id DESC LIMIT 10",
        (school_id, student_id)).fetchall()

    # Progression classe / niveau (parcours)
    prog_rows = conn.execute(
        "SELECT level, subject, progression FROM pg_progression "
        "WHERE school_id = ? ORDER BY id DESC LIMIT 60", (school_id,)).fetchall()

    # Activités récentes pour la classe de l'enfant
    activites = conn.execute(
        "SELECT title, type, date_activite, description FROM pg_activites "
        "WHERE school_id = ? AND (level = ? OR ?) ORDER BY date_activite DESC, id DESC LIMIT 6",
        (school_id, student['class_name'] or '', 1)).fetchall()

    # Cahier de textes récent pour la classe
    cahier = conn.execute(
        "SELECT date_seance, subject, lecon, evaluation FROM pg_cahier_textes "
        "WHERE school_id = ? AND level = ? ORDER BY date_seance DESC, id DESC LIMIT 5",
        (school_id, student['class_name'] or '')).fetchall()

    # Portfolio
    n_portfolio = conn.execute(
        "SELECT COUNT(*) AS c FROM pg_portfolio WHERE school_id = ? AND student_id = ?",
        (school_id, student_id)).fetchone()['c']

    # Domaine → scores moyens (réutilise la logique IDE)
    domain_scores = {}
    domain_skills = {}
    for dom, skills in IDE_DOMAINS:
        domain_skills[dom] = {s: None for s in skills}
    for r in evals:
        if r['domain'] in domain_skills and r['skill'] in domain_skills[r['domain']]:
            domain_skills[r['domain']][r['skill']] = NIVEAU_SCORES.get(r['niveau'], 60)
    for dom, skills in domain_skills.items():
        vals = [v for v in skills.values() if v is not None]
        if vals:
            domain_scores[dom] = round(sum(vals) / len(vals))

    return {
        'student': dict(student),
        'parcours': parcours,
        'parcours_label': PARCOURS_LABELS.get(parcours, parcours),
        'domain_scores': domain_scores,
        'domain_skills': domain_skills,
        'evals': [dict(e) for e in evals],
        'suivi': [dict(s) for s in suivi],
        'notes': [dict(n) for n in notes],
        'progression': [dict(p) for p in prog_rows],
        'activites': [dict(a) for a in activites],
        'cahier': [dict(c) for c in cahier],
        'n_portfolio': n_portfolio,
    }


# ─── LLM optionnel (compatible OpenAI) ─────────────────────────────────────
def _llm_available():
    return bool(config.AI_PROVIDER and config.AI_API_KEY)


def _system_prompt(parcours):
    return (
        "Tu es un assistant pédagogique pour un établissement scolaire "
        "('Maison Pakken'). Tu aides les enseignants à préparer, différencier, "
        "observer et suivre les élèves. Tu ne donnes JAMAIS de diagnostic médical "
        "ni automatique, et tu laisses toujours la décision pédagogique finale à "
        "l'enseignant. Réponds en français, de façon structurée, concrète et "
        "bienveillante. Parcours concerné : %s." % PARCOURS_LABELS.get(parcours, parcours)
    )


def llm_complete(messages, temperature=0.4):
    import urllib.request
    endpoint = (config.AI_ENDPOINT or "http://localhost:11434/v1").rstrip('/')
    url = endpoint + '/chat/completions'
    payload = json.dumps({
        "model": config.AI_MODEL or "gpt-4o-mini",
        "messages": messages, "temperature": temperature,
    }).encode('utf-8')
    req = urllib.request.Request(url, data=payload, headers={
        'Content-Type': 'application/json',
        'Authorization': 'Bearer ' + (config.AI_API_KEY or ''),
    })
    try:
        with urllib.request.urlopen(req, timeout=45) as resp:
            data = json.loads(resp.read().decode('utf-8'))
        return data['choices'][0]['message']['content']
    except Exception as exc:  # pragma: no cover — fallback règles
        log.warning('LLM échec (%s) → repli sur le moteur de règles', exc)
        return None


# ─── Génération : six familles + requête libre ─────────────────────────────
def _fmt_minutes(mins):
    try:
        mins = int(mins)
        if mins <= 0:
            return ""
    except Exception:
        return ""
    return f"{mins} min"


def gen_activite(context, domain=None, theme='', duree=None, difficulte='standard'):
    """Fonction A — Générateur d'activités (structure type recu)."""
    parcours = context['parcours']
    bank = _activity_bank(parcours)
    if domain and domain in bank:
        pool = bank[domain]
    else:
        pool = [act for acts in bank.values() for act in acts]
    act = _pick(pool, theme or domain or context['student'].get('full_name', 'x'))
    if not act:
        return {'titre': 'Activité libre', 'objectif': 'Explorer et s\'exprimer',
                'materiel': 'Matériel de la classe', 'duree': 15,
                'etapes': ['Présenter l\'activité', 'Laisser explorer', 'Échanger sur le vécu'],
                'evaluation': 'Participation et plaisir', 'facile': 'Accompagner davantage',
                'avance': 'Ajouter une contrainte douce'}
    res = dict(act)
    if theme and theme.strip() and theme.strip().lower() not in res['titre'].lower():
        res['titre'] = f"{res['titre']} — thème « {theme.strip()} »"
    if duree:
        res['duree'] = duree
    if difficulte == 'facile':
        res['etapes'] = res['etapes'][:2] + [res['facile']]
        res.pop('facile', None)
        res.pop('avance', None)
    elif difficulte == 'avance':
        res['etapes'] = res['etapes'][:2] + [res['avance']]
        res.pop('facile', None)
        res.pop('avance', None)
    res['duree_fmt'] = _fmt_minutes(res.get('duree'))
    res['domaine'] = domain if (domain and domain in bank) else 'Général'
    return res


def gen_seance(context, subject='', duree=None, theme=''):
    """Fonction B — Préparer une séance (déroulé en phases)."""
    parcours = context['parcours']
    bank = _activity_bank(parcours)
    pool = [act for acts in bank.values() for act in acts]
    corps = []
    for label in ('découverte', 'entraînement'):
        act = _pick(pool, subject + theme + label + context['student'].get('full_name', 'x'))
        if act:
            corps.append({'phase': label.capitalize(), 'duree': act.get('duree', 15),
                          'objectif': act['objectif'],
                          'materiel': act['materiel'],
                          'etapes': act['etapes']})
    accueil = {
        'phase': 'Accueil / mise en train', 'duree': 5,
        'objectif': 'Capter l\'attention et rappeler les règles',
        'materiel': 'Support visuel de départ', 'etapes': ['Raconter une courte mise en situation',
                                                           'Annoncer l\'objectif de la séance'],
    }
    closure = {
        'phase': 'Bilan / trace écrite', 'duree': 5,
        'objectif': 'Reformuler ce qui a été appris',
        'materiel': 'Carnet élève', 'etapes': ['Chacun reformule une idée-clé',
                                               'Consigner la trace (dessin ou écrit)'],
    }
    return {
        'titre': theme.strip() or 'Séance de ' + (subject.strip() or 'découverte'),
        'matiere': subject.strip() or '(domaine selon le parcours)',
        'duree_totale': (duree or (5 + sum(c.get('duree', 0) for c in corps) + 5)),
        'phases': [accueil] + corps + [closure],
        'evaluation': 'Observation des productions + reformulation orale (objectif de séance atteint / partiel / à poursuivre)',
        'differentiation': 'Prévoir une variante facilitante et une variante avancée (voir Différenciation).',
    }


_VERBES_ACQUIS = ('reconnaît', 'reconnait', 'réussit', 'reussit', 'maîtrise', 'maitrise', 'sait',
                  'performe', 'utilise', 'comprend', 'respecte', 'applique', 'nomme', 'identifie',
                  'écrit', 'ecrit', 'lit', 'résout', 'resout', 'partage', 's\'exprime', 'classe',
                  'confirme', 'a acquis', 'peut', 'fait seul', 'réussit à')
_VERBES_A_RENFORCER = ('confond', 'hésite', 'hesite', 'difficulté', 'difficulte', 'à renforcer',
                       'a renforcer', 'n\'arrive pas', 'n\'y arrive pas', 'erreur', 'oublie',
                       'doit encore', 'a du mal', 'du mal', 'ébranlé', 'instable', 'hésitant',
                       'hesitant', 'ne reconnaît pas', 'ne reconnait pas', 'mélange', 'melange')


def _detect_domain(text):
    text_l = (text or '').lower()
    matches = []
    for dom, skills in IDE_DOMAINS:
        score = 0
        if dom.lower() in text_l:
            score += 2
        for sk in skills:
            if sk.lower() in text_l:
                score += 1
        if score:
            matches.append((score, dom))
    matches.sort(reverse=True)
    return matches[0][1] if matches else 'Général'


def _pick_skill_from_text(domain, text):
    text_l = (text or '').lower()
    for dom, skills in IDE_DOMAINS:
        if dom == domain:
            for sk in skills:
                if sk.lower() in text_l:
                    return sk
    return None


def gen_observation(context, texte, child_name=''):
    """Fonction C — IA d'observation : structure un texte libre en fiche."""
    texte = (texte or '').strip()
    domaine = _detect_domain(texte)
    skill = _pick_skill_from_text(domaine, texte)
    acquis, a_renforcer = [], []
    for phrase_txt in texte.replace(';', '.').replace('\n', '.').split('.'):
        phrase = phrase_txt.strip()
        if not phrase:
            continue
        if any(v in phrase.lower() for v in _VERBES_ACQUIS) and not any(v in phrase.lower() for v in _VERBES_A_RENFORCER):
            acquis.append(phrase)
        elif any(v in phrase.lower() for v in _VERBES_A_RENFORCER):
            a_renforcer.append(phrase)
    if not acquis and not a_renforcer:
        acquis.append(texte)
    notion = skill or domaine
    suggestion = None
    if a_renforcer:
        bank = _activity_bank(context['parcours'])
        for dom, skills in IDE_DOMAINS:
            if dom == domaine and dom in bank and bank[dom]:
                act = _pick(bank[dom], ('renforc',) + skills)
                suggestion = act['titre']
    return {
        'domaine': domaine,
        'competence': notion,
        'acquis': acquis,
        'a_renforcer': a_renforcer,
        'suggestion': suggestion or 'Poursuivre avec des situations courtes et répétées.',
    }


def gen_progression(context):
    """Fonction D — Suivi de progression : compétences renforcées formulées sans stigmate."""
    domain_scores = context.get('domain_scores') or {}
    if not domain_scores:
        return {
            'pitch': 'Aucune compétence évaluée pour le moment : l\'analyse sera possible dès les premières évaluations.',
            'repel': {}, 'points_forts': [], 'a_renforcer': [], 'nb_eval': 0,
        }
    sorted_doms = sorted(domain_scores.items(), key=lambda kv: kv[1])
    a_renforcer = [(d, s) for d, s in sorted_doms[:3] if s < 75]
    points_forts = [(d, s) for d, s in sorted_doms if s >= 75]
    scores_skill = {}
    for dom, skills in context.get('domain_skills', {}).items():
        for sk, val in skills.items():
            if val is not None:
                scores_skill.setdefault(dom, []).append((sk, val))
    renforc_skills = []
    for dom, _ in a_renforcer:
        for sk, val in sorted(scores_skill.get(dom, []), key=lambda kv: kv[1]):
            if val < 75:
                renforc_skills.append({'domaine': dom, 'skill': sk, 'score': val})
    return {
        'pitch': ('Évolution favorable : ' + ', '.join(d for d, _ in points_forts[:3]) + '. '
                  if points_forts else '') + 'Des situations ciblées permettront de consolider les compétences en cours.',
        'repel': domain_scores,
        'points_forts': points_forts,
        'a_renforcer': [{'domaine': d, 'score': s} for d, s in a_renforcer],
        'renforc_skills': renforc_skills[:6],
        'nb_eval': len(context.get('evals', [])),
    }


def gen_cr_parent(context):
    """Fonction E — Compte rendu pour les parents (l'IA prépare, l'enseignant communique)."""
    ctx = context
    activites = ctx.get('activites') or []
    observations = ctx.get('suivi') or []
    nb_notes = len(ctx.get('notes') or [])
    items = []
    if activites:
        items.append({'label': 'En classe', 'texte': 'L\u2019élève a participé à : ' + ', '.join(
            (a.get('title') or 'activité').strip() for a in activites[:4])})
    if observations:
        last = observations[0]
        forces = last.get('forces') or ''
        if forces:
            items.append({'label': 'Points remarqués', 'texte': forces})
        diff = last.get('difficultes') or ''
        if diff:
            items.append({'label': 'Réussites à consolider', 'texte': diff})
    if nb_notes:
        items.append({'label': 'Évaluations récentes', 'texte': f'{nb_notes} évaluation(s) récente(s) dans le cahier de notes.'})
    if not items:
        items.append({'label': 'Vie de la classe', 'texte': 'L\u2019élève est bien intégré(e) dans son groupe et suit la progression de la classe.'})
    prog = gen_progression(context)
    bank = _activity_bank(context['parcours'])
    activite_famille = None
    if prog.get('a_renforcer'):
        renforc = prog['a_renforcer'][0]['domaine']
        if renforc in bank and bank[renforc]:
            act = _pick(bank[renforc], 'maison' + context['student'].get('full_name', 'x'))
            activite_famille = {'titre': act['titre'], 'etapes': act['etapes'][:3]}
    if not activite_famille:
        act = _pick([a for acts in bank.values() for a in acts], 'maison' + context['student'].get('full_name', 'x'))
        activite_famille = {'titre': act['titre'], 'etapes': act['etapes'][:3]}
    return {
        'elf': context['student'].get('full_name', 'élève'),
        'points': items,
        'activite_famille': activite_famille,
        'note_bienveillance': 'Message à relire et personnaliser par l\u2019enseignant avant envoi aux parents.',
    }


def gen_differentiation(context, objectif, niveau='standard'):
    """Fonction B bis — Différenciation sur 3 niveaux (A soutien / B standard / C avancé)."""
    if not objectif or not objectif.strip():
        objectif = 'Travailler la compétence ciblée de la séance'
    objectif = objectif.strip()
    themes = [l.strip() for l in objectif.replace(';', ',').split(',') if l.strip()] or [objectif]
    th = themes[0]
    return {
        'objectif': objectif,
        'niveaux': [
            {'niveau': 'A — Soutien', 'consigne': f'Refaire {th} avec un support visuel et un guidage pas à pas.',
             'support': 'Cartes-images, étayage oral, modèle à imiter', 'eval': 'Réussite dès la moitié de l\u2019exercice'},
            {'niveau': 'B — Standard', 'consigne': f'Réaliser {th} en autonomie.',
             'support': 'Exercice type du cahier, consigne claire et courte', 'eval': 'Réussite complète et autonome'},
            {'niveau': 'C — Avancé', 'consigne': f'Approfondir {th} : l\u2019appliquer à une situation nouvelle ou imaginer une variante.',
             'support': 'Situation problème, production ouverte', 'eval': 'Transposition correcte dans le nouveau contexte'},
        ],
    }


def _route_libre(texte, context):
    """Requête libre : choisit la meilleure famille selon les mots-clés."""
    t = (texte or '').lower()
    if any(k in t for k in ('compte rendu', 'parents', 'résumé', 'resume', 'infos aux parents', 'informer les parents')) and 'progression' not in t:
        return 'cr_parent'
    if any(k in t for k in ('différenc', 'different', '3 niveaux', 'soutien')) or 'adapt' in t:
        return 'differentiation'
    if any(k in t for k in ('observation', 'dictée', 'dictée libre', 'analyse ce texte', 'structure')) and ('progression' not in t):
        return 'observation'
    if any(k in t for k in ('progression', 'évolution', 'evolution', 'niveau', 'suivi des', 'progressé', 'progress')) or 'compétence' in t:
        return 'progression'
    if any(k in t for k in ('séance', 'seance', 'préparer une', 'preparer une', 'plan de cours')) or any(k in t for k in ('déroulé', 'deroule', 'cours de')):
        return 'seance'
    return 'activite'


# ─── Dispatcheur hybride ───────────────────────────────────────────────────
def _llm_prompt(kind, params, context):
    """Construit une question ciblée en n'envoyant QUE le contexte scoped."""
    lines = ['Contexte (scoped, uniquement les données utiles) :']
    st = context['student']
    lines.append(f"- Élève : {st.get('full_name', '')} — Classe : {st.get('class_name', '')} ({context['parcours_label']})")
    if context['domain_scores']:
        lines.append("- Scores par domaine : " + ', '.join(f"{d} ({s})" for d, s in sorted(context['domain_scores'].items())))
    if context['evals']:
        evs = context['evals'][:8]
        lines.append("- Dernières évaluations : " + '; '.join(
            f"{e['domain']}/{e['skill']} → {NIVEAU_LABELS.get(e['niveau'], e['niveau'])}" for e in evs))
    if context['activites']:
        lines.append("- Activités récentes de la classe : " + ', '.join((a.get('title') or '') for a in context['activites'][:4]))
    if context['suivi']:
        s = context['suivi'][0]
        lines.append(f"- Dernier suivi : forces={s.get('forces') or '∅'} / difficultés={s.get('difficultes') or '∅'}")
    lines.append('')
    prompts = {
        'activite': "Propose une activité pédagogique structurée (titre, objectif, durée, matériel, "
                    "étapes numérotées, évaluation, variante facilitante, variante avancée). Thème/cadre : "
                    f"{params.get('theme') or params.get('prompt') or 'libre'}.",
        'seance': "Prépare le déroulé d'une séance en phases (accueil, corps, bilan) avec durées, objectifs, "
                  "matériel, évaluation et une piste de différenciation. Cadre : "
                  f"{params.get('theme') or params.get('prompt') or 'libre'}.",
        'differentiation': "Produis une différenciation en 3 niveaux : A soutien, B standard, C avancé "
                           "(consigne, support, évaluation par niveau). Objectif : "
                           f"{params.get('objectif') or params.get('prompt') or 'libre'}.",
        'observation': "Structure le texte d'observation libre suivant en une fiche : domaine, compétence, "
                       "acquis, à renforcer, et une suggestion d'activité : " +
                       str(params.get('texte') or params.get('prompt') or ''),
        'progression': "Analyse la progression de l'élève de façon bienveillante et sans stigmate : points "
                       "forts, compétences en cours de renforcement, suggestion d'activités.",
        'cr_parent': "Rédige un projet de compte-rendu pour les parents : ce qui se passe en classe cette "
                     "période, réussites à consolider, et une activité simple à faire à la maison.",
    }
    return '\n'.join(lines) + '\n\n' + prompts.get(kind, prompts['activite'])


def generate(kind, params, context):
    """Point d'entrée du moteur hybride.

    Si un fournisseur LLM est configuré (+clé), on tente une génération enrichie
    via l'endpoint compatible OpenAI en ne transmettant QUE le contexte scoped.
    En cas d'échec (ou sans clé), on retombe sur les règles locales.
    """
    params = params or {}
    rules = {
        'activite': lambda: gen_activite(context, domain=params.get('domaine'), theme=params.get('theme'),
                                         duree=params.get('duree'), difficulte=params.get('difficulte', 'standard')),
        'seance': lambda: gen_seance(context, subject=params.get('matiere'), duree=params.get('duree'),
                                     theme=params.get('theme')),
        'differentiation': lambda: gen_differentiation(context, params.get('objectif') or params.get('theme') or ''),
        'observation': lambda: gen_observation(context, params.get('texte') or params.get('prompt') or '',
                                               child_name=context['student'].get('full_name', '')),
        'progression': lambda: gen_progression(context),
        'cr_parent': lambda: gen_cr_parent(context),
    }
    if kind == 'libre':
        kind = _route_libre(params.get('prompt') or params.get('texte') or '', context)
    if kind not in rules:
        kind = 'activite'
    result = rules[kind]()
    engine = 'regles'
    if _llm_available():
        messages = [
            {'role': 'system', 'content': _system_prompt(context['parcours'])
             + ' Renvoie uniquement le contenu structuré demandé, en français.'},
            {'role': 'user', 'content': _llm_prompt(kind, params, context)},
        ]
        raw = llm_complete(messages, temperature=0.5)
        if raw and raw.strip():
            result = {'raw': raw}
            engine = 'ia'
    return {'engine': engine, 'kind': kind, 'result': result, 'context_label':
            context['student'].get('full_name', '') + ' — ' + context.get('parcours_label', '')}