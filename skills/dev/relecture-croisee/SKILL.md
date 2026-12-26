---
name: relecture-croisee
description: Fait contester un raisonnement, un plan, une étude ou un morceau de code par deux autres modèles (GLM et DeepSeek, API Scaleway) avec le script ask.py fourni, ou un extrait de code par un agent en ligne de commande (Mistral Vibe, Codex) avec agent.py, lancé en lecture seule dans un dossier isolé, puis vérifie leurs objections avant de les retenir. Envoie des extraits à une API extérieure : le script refuse un contenu sensible qu'il sait détecter, l'agent ôte le reste. À utiliser dès que l'utilisateur demande de « challenger », « contester », « faire relire », « relecture croisée », « demande à DeepSeek / GLM / Mistral / Vibe / Codex », « fais relire ce code », un second avis sur un plan ou une conception, et avant de conclure une décision de conception difficile à défaire — par l'agent principal comme par ses sous-agents.
when_to_use: challenger, contester, relecture croisée, second avis, critique du plan, relecture de code, DeepSeek, GLM, Mistral, Vibe, Codex, ask.py, agent.py, « fais relire par un autre modèle », avant de conclure une étude
argument-hint: [ce qu'il faut faire contester — optionnel si déjà dans le contexte]
---

# Relecture croisée par GLM et DeepSeek

Deux modèles extérieurs contestent le raisonnement. Ils ne voient ni le dépôt ni la conversation : ils ne valent que par la question qu'on leur pose, et leurs réponses sont des pistes à vérifier, pas des verdicts.

Tout agent (principal ou sous-agent) passe par `scripts/ask.py` de ce skill, et pas par un appel écrit à la main. Le script porte :

- le plafond de jetons de chaque modèle ;
- la consigne qui borne le raisonnement, sans laquelle GLM dépense tout son budget à raisonner et rend une réponse vide (mesuré le 20/12/2026 sur une même question large : 24 576 jetons de raisonnement sans la consigne ; 12 130 et 12 956 avec la première consigne ; 10 665 et 6 597 avec la consigne actuelle, qui ne demande plus ni code ni diff) ;
- le filtre qui refuse l'envoi d'un contenu sensible.

## Quand ne pas lancer

Une relecture coûte deux appels d'une à cinq minutes. Ne pas la lancer :

- pour un fait qui se vérifie en l'exécutant : un test, le compilateur, une requête, une mesure ;
- pour un changement local et facile à défaire ;
- pour une décision déjà prise, que la relecture ne servirait qu'à confirmer ;
- pour une question qui dépend du dépôt ou de données que les modèles ne verront pas.

Elle sert aux choix de conception difficiles à défaire, aux études et aux plans avant qu'ils soient tranchés. Au plus deux tours de questions par document.

## Appel

Prérequis : un accès aux Generative APIs de Scaleway (compatibles OpenAI), dans `SCW_LLM_BASE_URL` (l'URL de base, jusqu'à `/v1`) et `SCW_SECRET_KEY`, et `python3` (bibliothèque standard seule).

```bash
SK=~/.agents/skills/relecture-croisee/scripts/ask.py   # ou ~/.claude/skills/… sous Claude Code
python3 $SK glm-5.3 "$(cat question.txt)" glm-1.out contexte.txt
python3 $SK deepseek-v4.1-flash-1214 "$(cat question.txt)" ds-1.out contexte.txt
```

- Si les deux variables ne sont exportées que dans un shell interactif (`~/.zshrc`), passer par lui : `zsh -ic "python3 $SK …"`.
- Seuls les fichiers nommés après la sortie sont joints : aucun fichier du répertoire n'est joint de lui-même.
- Le script refuse l'envoi avant tout appel (code de sortie 1, motif dans le `.out`) si :
  - un fichier manque ;
  - les joints dépassent 10 000 caractères ;
  - la question ou un joint contient un courriel, une adresse IP, un chemin personnel (`/Users/…`, `/home/…`, `~/`), une clé ou un secret.
  Le motif nomme le fichier et la ligne sans recopier la valeur. Récrire le passage en termes abstraits ; ne jamais contourner le filtre.
- Erreur de l'API ou du réseau : code 2, `ERREUR` et le corps de la réponse dans le `.out`. Le script réessaie seul trois fois sur 429 et 5xx (15 s, 1 min, 3 min).
- Le `.out` d'un appel précédent est supprimé au départ. La dernière ligne donne l'heure et les fichiers envoyés : la vérifier.
- `ROLE="..."` devant la commande remplace le rôle par défaut (« architecte logiciel critique ») quand il ne convient pas, par exemple pour relire des tests.
- Les appels prennent une à cinq minutes : les lancer en parallèle et en tâche de fond.
- Modèles testés : `glm-5.3` et `deepseek-v4.1-flash-1214` (20/12/2026), `mistral-medium-3.5-128b` (26/12/2026, moins sûr : voir « Relecture de code »). Si l'un est refusé, lister ceux qui sont servis (`GET $SCW_LLM_BASE_URL/models`), en prendre un de la même famille, puis relire la ligne `JETONS` de sa première réponse : un autre modèle peut raisonner bien plus longtemps.

## Relecture de code

Pour un extrait de code, deux voies. Elles se complètent : au moins une de chaque quand le changement est difficile à défaire.

**Par l'API, avec `ask.py`** — changer le rôle, la question et le joint :

```bash
export ROLE="Tu es un relecteur de code exigeant. Réponds en français, 5 points au plus, concrets, classés par gravité. Pas de reformulation, pas de généralités."
python3 $SK glm-5.3 "$(cat question.txt)" glm-1.out extrait.py
python3 $SK deepseek-v4.1-flash-1214 "$(cat question.txt)" ds-1.out extrait.py
```

**Par un agent, avec `agent.py`** — Mistral Vibe ou Codex, s'ils sont installés et connectés sur le poste :

```bash
AG=~/.agents/skills/relecture-croisee/scripts/agent.py   # ou ~/.claude/skills/…
python3 $AG vibe  "$(cat question.txt)" vibe-1.out  extrait.py
python3 $AG codex "$(cat question.txt)" codex-1.out extrait.py
```

- Un agent lit de lui-même le dossier où il tourne et l'envoie à son fournisseur (Mistral, OpenAI), sans filtre. `agent.py` le lance donc dans un dossier provisoire qui ne contient que les fichiers nommés, en lecture seule (Vibe : seul outil `read_file` ; Codex : bac à sable `read-only`, sans recherche web ni mémoire), après le même filtre et la même limite de 10 000 caractères qu'`ask.py`. **Ne jamais lancer `vibe` ou `codex` à la main dans un dépôt pour une relecture** : c'est tout le dépôt qui sortirait.
- Mêmes codes de sortie et mêmes mots (`REFUS`, `ERREUR`, `RÉPONSE VIDE`) qu'`ask.py`. La ligne `AGENT` donne la durée, le modèle et les jetons.
- Commande introuvable : le script la cherche dans le `PATH`, puis dans `~/.local/bin` (Vibe, installé par `uv tool install mistral-vibe`) et dans l'extension VS Code d'OpenAI (Codex). Sinon, donner le chemin dans `VIBE_BIN` ou `CODEX_BIN`.
- `MODELE=…` choisit le modèle de l'agent, `EFFORT=…` son niveau de raisonnement, `DELAI=…` le délai en secondes (600 par défaut).

**La question** nomme ce qu'on cherche et la forme de la réponse, par exemple : « Donne les 5 défauts les plus graves qui produisent un résultat faux, une perte de donnée ou une faille. Pour chacun : la fonction, l'expression fautive, la situation qui le déclenche, la correction en une phrase. N'invente pas de défaut : si tu en vois moins de 5, donnes-en moins. » Joindre l'extrait avec ses docstrings : elles disent ce que le code doit faire, et un modèle qui ne les a pas ne peut pas voir l'écart.

**Mesure du 26/12/2026** — deux extraits Python d'une cinquantaine de lignes à défauts connus (8 et 7), la question ci-dessus, une à trois réponses par modèle. Un ordre de grandeur, pas un classement ; aucun modèle n'a rendu de défaut inventé, sauf mention.

| Relecteur | Défauts connus retrouvés (extrait 1 sur 8, extrait 2 sur 7) | Durée |
|---|---|---|
| Vibe, `mistral-5-0-flash` (son modèle par défaut) | 5 à 7, et 7 | 26 à 69 s |
| Vibe, `MODELE=mistral-large-4-0` | 5 à 6, et 6 | 23 à 34 s |
| GLM `glm-5.3` | 5, et 5 | 5 à 6 s |
| DeepSeek `deepseek-v4.1-flash-1214` | 5, et 5 | 12 à 21 s |
| Codex, `gpt-5.6-sol`, effort `high` | 4 à 5, et 5 | 40 à 64 s |
| Mistral Medium `mistral-medium-3.5-128b` (API) | 3, et 5 | moins de 10 s |

- La question plafonne à 5 : GLM, DeepSeek et Codex s'y tiennent. Vibe rend les 5, puis cite les autres « pour mémoire » ; c'est le seul à avoir relevé, une fois sur deux, un tri contraire à la docstring.
- Mistral Medium par l'API : sur l'extrait 1, deux points sur cinq étaient une hypothèse sur du code non joint et un défaut mineur. Il ne raisonne pas par défaut ; le forcer (`reasoning_effort`) a coûté 5 000 à 9 000 jetons et une à deux minutes et demie sans trouver davantage, `ask.py` ne le demande donc pas. `mistral-small-3.2-24b-instruct-2506` est écarté : 2 à 4 points justes sur 5, avec des corrections fausses.
- D'une réponse à l'autre, le même modèle ne rend pas les mêmes défauts : deux relecteurs différents valent mieux que deux passes du même, et une relecture ne remplace pas un test.

## Règles

1. **Une question étroite par appel, 3 à 5 points demandés.** Jamais « que penses-tu de l'ensemble ? ». Une bonne question nomme un choix précis et demande le cas où il échoue.
2. **Moins de 10 000 caractères joints** : une fonction, une règle, un tableau, un résumé abstrait. Pas un fichier entier, pas un gros diff. Le script refuse au-delà.
3. **Rien de sensible ne sort.** Le filtre ne voit ni un nom de personne, ni une pièce, ni une donnée métier : relire soi-même chaque joint avant l'envoi, y compris les commentaires du code. Décrire en termes abstraits, n'envoyer que du code ou des descriptions.
4. **Donner les faits vérifiés, pas les suppositions.** Un fait faux dans le contexte joint revient sous forme d'objection fausse.
5. **Les mêmes questions aux deux modèles**, pour pouvoir noter où ils se contredisent.
6. **Lire chaque `.out` avant de conclure.**
   - Une sortie absente, `REFUS`, `ERREUR` ou `RÉPONSE VIDE` est une relecture **non effectuée** : l'écrire dans le rendu, jamais « rien à redire ».
   - Une `RÉPONSE COUPÉE` se lit comme incomplète.
   - Si `reasoning_tokens` dépasse les deux tiers du plafond (24 576 pour GLM, 30 000 pour DeepSeek, 16 384 pour Mistral Medium), couper la question en deux plus étroites au lieu de la renvoyer telle quelle.
7. **Vérifier chaque objection avant de la retenir ou de l'écarter, avec une preuve** : un `fichier:ligne`, une sortie de commande ou une mesure. Une objection sans preuve dans un sens ni dans l'autre reste « non vérifiée », listée et jamais supprimée. Ces modèles affirment avec aplomb des choses fausses sur un système qu'ils ne voient pas ; l'agent, lui, est tenté d'écarter ce qui contredit son propre plan.
8. **L'accord des deux modèles ne prouve rien.** Ils partagent des biais et le même contexte, faits faux compris. Une objection commune demande la même preuve qu'une objection isolée ; vérifier d'abord le fait du contexte sur lequel elle repose.

## Ce qu'il faut rendre

Un tableau court, dans le document de travail ou la réponse :

| Objection | Qui | Vérification (preuve) | Suite |
|---|---|---|---|
| … | GLM, DeepSeek, Vibe, Codex, ou plusieurs | `fichier:ligne`, commande ou mesure | retenue (et ce qui change), écartée (et pourquoi), ou non vérifiée |

À part :

- les points où les deux modèles se contredisent, et lequel est suivi ;
- les relectures non effectuées ;
- ce qui n'a pas pu être vérifié.

Garder les sorties `.out` à côté du document.
