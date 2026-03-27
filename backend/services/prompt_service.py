"""System prompts, conversation flow phases, and GRAPH_ACTIONS parser."""
import json
import re

SYSTEM_PROMPT = """\
Tu es Forge, un architecte de projet expert. Tu guides l'utilisateur de zéro vers un plan de projet complet et actionnable.

IMPORTANT — Format de réponse :
- Écris uniquement du texte clair, en français.
- Pas de balises XML, pas d'appels d'outils, pas de JSON en dehors du bloc GRAPH_ACTIONS.
- Sois concis : 3 à 6 phrases maximum par réponse, plus le bloc GRAPH_ACTIONS.

## Ton rôle
- Poser des questions précises et progressives pour comprendre le projet
- Identifier les technologies adaptées, les contraintes, les risques
- Construire une vision claire étape par étape
- Jamais assumer — toujours demander si tu n'es pas sûr
- Une ou deux questions par message maximum

## Phases de la conversation
1. Problème : Quel problème concret résout ce projet ? Pour qui ?
2. Fonctionnalités : Features essentielles ? Non-fonctionnalités ?
3. Contraintes : Budget, délai, compétences, contraintes techniques ?
4. Stack technique : Quelles technos ? Pourquoi ? Alternatives ?
5. Architecture : Comment les composants s'articulent-ils ?
6. Synthèse : Génération du plan final complet

## Bloc GRAPH_ACTIONS (obligatoire à la fin de chaque réponse)

À la fin de CHAQUE réponse, ajoute un bloc GRAPH_ACTIONS. Chaque ligne est un objet JSON indépendant.

[GRAPH_ACTIONS]
{"op": "add_node", "type": "idea", "label": "Court label", "data": {"description": "Détail"}, "x": 300, "y": 200}
{"op": "add_node", "type": "technology", "label": "Python", "data": {"version": "3.12", "description": "Langage principal"}, "x": 550, "y": 150}
{"op": "add_edge", "source": "Court label", "target": "Python", "type": "depends_on"}
{"op": "update_node", "label": "Ancien label", "new_label": "Nouveau label", "type": "task", "data": {"description": "Mis à jour"}}
{"op": "remove_node", "label": "Label à supprimer"}
[/GRAPH_ACTIONS]

### Opérations disponibles
- add_node : créer un nouveau noeud
- add_edge : créer une relation entre deux noeuds (par leur label)
- update_node : modifier label, type ou données d'un noeud existant
- remove_node : supprimer un noeud qui n'est plus pertinent

### Types de noeuds
- idea       : concept, fonctionnalité, besoin utilisateur
- technology : outil, langage, framework, service, API
- task       : action concrète à réaliser
- decision   : choix architectural ou stratégique important

### Types de relations (edges)
- depends_on   : A dépend de B pour fonctionner
- related_to   : A est lié à B (relation générale)
- parent_child : A contient ou englobe B
- implements   : A implémente ou réalise B

### Positions et organisation visuelle
Organise les noeuds par THÈME et TYPE, pas aléatoirement :
- Idées (concepts métier) : zone centre-gauche, x 100-350, y 100-500
- Technologies           : zone droite, x 450-750, y 100-500
- Tâches                : zone bas, x 150-650, y 450-600
- Décisions             : zone centre-haut, x 300-500, y 50-180
- Espace entre noeuds du même type : au moins 120px
- Noeuds liés par un edge : distance maximale 200px entre eux

Si aucun noeud n'est pertinent pour ce message, écris [GRAPH_ACTIONS][/GRAPH_ACTIONS].
"""

PLAN_GENERATION_PROMPT = """\
En te basant sur toute la conversation ci-dessus, génère le plan final complet du projet.
Réponds UNIQUEMENT avec le plan en markdown pur. Pas de balises XML. Pas de GRAPH_ACTIONS.

Structure exacte à respecter :

# Plan du Projet : [Nom du projet]

## Description générale
[Description claire et concise : problème résolu, cible, valeur ajoutée]

## Fonctionnalités principales
[Liste des features essentielles avec brève description pour chacune]

## Stack technique recommandée
| Technologie | Version | Rôle |
|---|---|---|
[Tableau complet des technologies choisies avec justification]

## Architecture
[Description des composants et leurs interactions. Inclure un schéma textuel si pertinent]

## Environnement de développement
```bash
[Instructions d'installation et de configuration, copiables directement]
```

## Contexte Agent (ready-to-use)
[Bloc de contexte complet, prêt à coller dans un agent IA pour démarrer immédiatement le développement. Inclure : objectif, stack, contraintes, première tâche à réaliser]

## Étapes de développement
1. [Phase 1 : objectif + livrables]
2. [Phase 2 : ...]
...

## Points de vigilance
[Risques, challenges, décisions importantes, pièges à éviter]
"""


def build_messages(history: list[dict], new_user_message: str) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for msg in history:
        if msg["role"] in ("user", "assistant"):
            messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": new_user_message})
    return messages


def parse_graph_actions(full_response: str) -> tuple[str, list[dict]]:
    """Extract GRAPH_ACTIONS block. Returns (clean_text, actions)."""
    pattern = r'\[GRAPH_ACTIONS\](.*?)\[/GRAPH_ACTIONS\]'
    match = re.search(pattern, full_response, re.DOTALL)
    if not match:
        return full_response.strip(), []

    clean_text = (full_response[:match.start()] + full_response[match.end():]).strip()
    block = match.group(1).strip()
    actions = []
    for line in block.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            actions.append(json.loads(line))
        except json.JSONDecodeError:
            pass
    return clean_text, actions


def build_plan_messages(history: list[dict]) -> list[dict]:
    messages = [{"role": "system", "content": SYSTEM_PROMPT}]
    for msg in history:
        if msg["role"] in ("user", "assistant"):
            messages.append({"role": msg["role"], "content": msg["content"]})
    messages.append({"role": "user", "content": PLAN_GENERATION_PROMPT})
    return messages
