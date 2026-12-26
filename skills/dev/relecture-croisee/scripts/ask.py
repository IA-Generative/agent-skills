"""python3 ask.py <modele> "question" sortie.out [fichier_joint ...]

Pose UNE question etroite a un modele de l'API Scaleway (compatible OpenAI) et ecrit sa reponse dans sortie.out,
suivie d'une ligne JETONS (consommation, dont le raisonnement), de fin=stop ou fin=length, de l'heure et des
fichiers envoyes.
Modeles testes : glm-5.3 et deepseek-v4.1-flash-1214 (2026-12-20), mistral-medium-3.5-128b (2026-12-26).
Fichiers joints : seulement ceux nommes (aucun n'est joint de lui-meme), 10 000 caracteres au plus en tout.
Avant l'envoi, la question et les joints sont filtres : courriel, adresse IP, chemin personnel, cle ou secret
bloquent l'appel (sortie.out dit quel fichier et quelle ligne, sans recopier la valeur). Un nom de personne ne se
detecte pas : c'est a l'agent de l'oter.
Variables : SCW_LLM_BASE_URL et SCW_SECRET_KEY (visibles dans un zsh interactif : zsh -ic '...').
ROLE (facultatif) remplace la consigne de role par defaut.
Code de sortie : 0 reponse ecrite (meme coupee), 1 refus avant l'envoi, 2 erreur de l'API ou du reseau."""
import datetime, json, os, re, sys, time, urllib.error, urllib.request

LIMITE_JOINTS = 10000
# Plafond de jetons de sortie, raisonnement compris. Au-dela, l'API refuse la demande (HTTP 400) : 24 576 pour GLM,
# 16 384 pour Mistral Medium (mesure le 2026-12-26).
PLAFONDS = {"glm": 24576, "mistral-medium": 16384}
# Consigne de l'utilisateur du 2026-12-20 : sans elle, GLM depensait tout son plafond a raisonner et rendait une
# reponse vide. Les lignes « passe a l'action » et « diff » de la premiere version ont ete otees apres la relecture
# croisee du skill (le modele n'a aucun outil et doit rendre une critique) ; la ligne qui borne le raisonnement reste.
REGLES = """RÈGLES D'EXÉCUTION ET DE RAISONNEMENT :
- Réfléchis de manière ultra-concise (maximum 5 à 8 lignes internes). Ne réécris pas l'énoncé et n'explore pas de cas limites non demandés.
- Si tu hésites entre deux objections, garde la plus solide sans débattre.
- Réponds directement en prose : ni préambule, ni code, ni diff.

"""
ROLE_PAR_DEFAUT = ("Tu es un architecte logiciel critique. Tu contestes un raisonnement. Réfléchis brièvement. "
  "Réponds en français, 5 points au plus, concrets et classés par importance, chacun avec ce que tu changerais. "
  "Pas de reformulation, pas de généralités.")
SENSIBLE = {
  "courriel": re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"),
  "adresse IP": re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
  "chemin personnel": re.compile(r"/(?:Users|home)/\w+|~/"),
  "clé ou secret": re.compile(r"\b(?:sk-|ghp_|gho_|github_pat_|xox[bp]-|AKIA)\w{8,}|BEGIN [A-Z ]*PRIVATE KEY"
                              r"|Bearer\s+[\w.-]{20,}|(?:password|mot de passe|secret|token)\s*[:=]\s*\S{6,}", re.I),
}
REESSAIS = (15, 60, 180)  # secondes, sur 429 et 5xx seulement


def ecrire(chemin, texte):
  provisoire = chemin + ".tmp"
  with open(provisoire, "w", encoding="utf-8") as f:
    f.write(texte)
  os.replace(provisoire, chemin)


def pied(joints):
  return f"\nHEURE {datetime.datetime.now().isoformat(timespec='seconds')} JOINTS {json.dumps(joints)}"


def refuser(out, motif, joints):
  ecrire(out, "REFUS AVANT ENVOI : " + motif + pied(joints))
  sys.exit(1)


def contenu_sensible(nom, texte):
  secret = os.environ.get("SCW_SECRET_KEY")
  for numero, ligne in enumerate(texte.splitlines(), 1):
    if secret and secret in ligne:
      return f"{nom}, ligne {numero} : la clé de l'API"
    for nature, motif in SENSIBLE.items():
      if motif.search(ligne):
        return f"{nom}, ligne {numero} : {nature}"
  return None


def appeler(req):
  for attente in REESSAIS + (None,):
    try:
      return json.load(urllib.request.urlopen(req, timeout=500))
    except urllib.error.HTTPError as e:
      corps = e.read().decode("utf-8", "replace")[:500]
      if attente is None or not (e.code == 429 or e.code >= 500):
        raise RuntimeError(f"HTTP {e.code} : {corps}") from None
      time.sleep(attente)


def main():
  if len(sys.argv) < 4:
    sys.exit(__doc__)
  model, question, out, joints = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
  # Une sortie d'un appel precedent ne doit jamais passer pour la reponse de celui-ci.
  for chemin in (out, out + ".tmp"):
    if os.path.exists(chemin):
      os.remove(chemin)
  textes = {}
  for nom in joints:
    if not os.path.isfile(nom):
      refuser(out, f"fichier joint introuvable : {nom}", joints)
    textes[nom] = open(nom, encoding="utf-8").read()
  taille = sum(len(t) for t in textes.values())
  if taille > LIMITE_JOINTS:
    refuser(out, f"{taille} caractères joints, {LIMITE_JOINTS} au plus : joindre un extrait ou un résumé", joints)
  for nom, texte in [("question", question), *textes.items()]:
    trouve = contenu_sensible(nom, texte)
    if trouve:
      refuser(out, f"contenu sensible ({trouve}) : le décrire en termes abstraits", joints)
  plafond = next((v for k, v in PLAFONDS.items() if model.startswith(k)), 30000)
  ctx = "\n".join(textes.values())
  body = {"model": model, "max_tokens": plafond, "messages": [
    {"role": "system", "content": REGLES + (os.environ.get("ROLE") or ROLE_PAR_DEFAUT)},
    {"role": "user", "content": (ctx + "\n\n" if ctx else "") + "QUESTION : " + question}]}
  try:
    req = urllib.request.Request(os.environ["SCW_LLM_BASE_URL"].rstrip("/") + "/chat/completions",
      json.dumps(body).encode(), {"Authorization": "Bearer " + os.environ["SCW_SECRET_KEY"],
                                  "Content-Type": "application/json"})
    r = appeler(req)
    c = r["choices"][0]
    fin = c.get("finish_reason")
    texte = (c.get("message") or {}).get("content") or ""
    if not texte:
      texte = "(RÉPONSE VIDE : pose une question plus étroite)"
    elif fin != "stop":
      texte = "(RÉPONSE COUPÉE, à lire comme incomplète)\n\n" + texte
    ecrire(out, texte + "\n\nJETONS " + json.dumps(r.get("usage")) + f" fin={fin}" + pied(joints))
  except Exception as e:
    ecrire(out, "ERREUR " + str(e)[:600] + pied(joints))
    sys.exit(2)


if __name__ == "__main__":
  main()
