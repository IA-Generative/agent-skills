"""python3 agent.py <vibe|codex> "question" sortie.out fichier [fichier ...]

Fait relire des fichiers par un agent en ligne de commande (Mistral Vibe ou Codex d'OpenAI) et ecrit sa reponse
dans sortie.out, suivie d'une ligne AGENT (commande, modele, duree, jetons quand l'agent les donne), de l'heure et
des fichiers envoyes.
Un agent lit de lui-meme le dossier ou il tourne et l'envoie a son fournisseur. Le script le lance donc dans un
dossier provisoire qui ne contient que les fichiers nommes, sans depot git, et en lecture seule : Vibe n'a que
l'outil de lecture de fichier, Codex tourne en bac a sable « read-only », sans recherche web ni memoire.
Avant le lancement, la question et les fichiers passent le meme filtre que ask.py (courriel, adresse IP, chemin
personnel, cle ou secret ; 10 000 caracteres au plus en tout).
Variables facultatives : VIBE_BIN, CODEX_BIN (chemin de la commande), MODELE (modele de l'agent), EFFORT (niveau
de raisonnement : --thinking de Vibe, --effort de Codex ; « high » par defaut pour Codex), DELAI (secondes, 600).
Code de sortie : 0 reponse ecrite, 1 refus avant le lancement, 2 erreur de l'agent, reponse vide ou delai depasse."""
import glob, json, os, re, shutil, subprocess, sys, tempfile, time

sys.dont_write_bytecode = True  # pas de __pycache__ dans le dossier du skill
from ask import LIMITE_JOINTS, contenu_sensible, ecrire, pied, refuser

CONSIGNE = ("Relecture seule. Les fichiers du dossier courant sont les seuls à lire : {noms}. "
            "Ne modifie rien, n'exécute rien, ne cherche rien ailleurs. Réponds en français.\n\n")


def trouver(agent):
  """Chemin de la commande : la variable, puis le PATH, puis les emplacements d'installation connus."""
  force = os.environ.get(agent.upper() + "_BIN")
  if force:
    return force if os.path.isfile(force) else None
  chemin = shutil.which(agent)
  if chemin:
    return chemin
  maison = os.path.expanduser("~")
  if agent == "vibe":
    candidats = [os.path.join(maison, ".local", "bin", "vibe")]
  else:  # Codex n'a pas de commande dans le PATH quand seule l'extension VS Code est installee.
    candidats = sorted(glob.glob(os.path.join(maison, ".vscode", "extensions", "openai.chatgpt-*", "bin", "*", "codex")),
                       key=os.path.getmtime, reverse=True)
  return next((c for c in candidats if os.path.isfile(c)), None)


def commande(agent, binaire, dossier, prompt, reponse, export):
  modele, effort = os.environ.get("MODELE"), os.environ.get("EFFORT")
  if agent == "vibe":
    cmd = [binaire, "--workdir", dossier, "--trust", "--enabled-tools", "read_file", "--max-turns", "6",
           "--output", "text", "--output-dir", export]
    cmd += (["--model", modele] if modele else []) + (["--thinking", effort] if effort else [])
    return cmd + ["-p", prompt]
  cmd = [binaire, "exec", "-C", dossier, "-s", "read-only", "--skip-git-repo-check", "--ephemeral",
         "--no-read-memories", "--web-search", "disabled", "--color", "never", "--effort", effort or "high",
         "-o", reponse]
  return cmd + (["-m", modele] if modele else []) + [prompt]


def bilan(agent, export, journal):
  """Modele et jetons, quand l'agent les laisse quelque part. Rien n'est invente : une valeur absente reste absente."""
  infos = {}
  if agent == "vibe":
    try:
      e = json.load(open(os.path.join(export, "export.json"), encoding="utf-8"))
      infos["jetons"] = (e.get("usage") or {}).get("total_tokens")
      infos["modele"] = (e.get("config") or {}).get("active_model") or (e.get("config") or {}).get("catalog_default_model")
    except (OSError, ValueError):
      pass
  else:
    m = re.search(r"tokens used[ \t]*\n[ \t]*(\d[\d \u00a0\u202f,.]*)", journal)
    if m:
      infos["jetons"] = int(re.sub(r"\D", "", m.group(1)) or 0)
    m = re.search(r"^model:\s*(\S+)", journal, re.M)
    if m:
      infos["modele"] = m.group(1)
  if os.environ.get("MODELE"):
    infos["modele"] = os.environ["MODELE"]
  return {k: v for k, v in infos.items() if v}


def main():
  if len(sys.argv) < 5 or sys.argv[1] not in ("vibe", "codex"):
    sys.exit(__doc__)
  agent, question, out, joints = sys.argv[1], sys.argv[2], sys.argv[3], sys.argv[4:]
  for chemin in (out, out + ".tmp"):
    if os.path.exists(chemin):
      os.remove(chemin)
  textes = {}
  for nom in joints:
    if not os.path.isfile(nom):
      refuser(out, f"fichier introuvable : {nom}", joints)
    textes[nom] = open(nom, encoding="utf-8").read()
  if len({os.path.basename(n) for n in joints}) != len(joints):
    refuser(out, "deux fichiers portent le même nom : les renommer", joints)
  taille = sum(len(t) for t in textes.values())
  if taille > LIMITE_JOINTS:
    refuser(out, f"{taille} caractères joints, {LIMITE_JOINTS} au plus : joindre un extrait", joints)
  for nom, texte in [("question", question), *textes.items()]:
    trouve = contenu_sensible(nom, texte)
    if trouve:
      refuser(out, f"contenu sensible ({trouve}) : le décrire en termes abstraits", joints)
  binaire = trouver(agent)
  if not binaire:
    refuser(out, f"commande {agent} introuvable : l'installer ou donner son chemin dans {agent.upper()}_BIN", joints)
  delai = int(os.environ.get("DELAI") or 600)
  with tempfile.TemporaryDirectory(prefix="relecture-") as racine:
    dossier, export, reponse = (os.path.join(racine, n) for n in ("fichiers", "export", "reponse.txt"))
    os.mkdir(dossier)
    for nom, texte in textes.items():
      with open(os.path.join(dossier, os.path.basename(nom)), "w", encoding="utf-8") as f:
        f.write(texte)
    prompt = CONSIGNE.format(noms=", ".join(os.path.basename(n) for n in joints)) + question
    debut = time.time()
    try:
      r = subprocess.run(commande(agent, binaire, dossier, prompt, reponse, export), cwd=dossier,
                         stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=delai)
    except subprocess.TimeoutExpired:
      ecrire(out, f"ERREUR délai de {delai} s dépassé" + pied(joints))
      sys.exit(2)
    duree = round(time.time() - debut)
    texte = r.stdout if agent == "vibe" else (open(reponse, encoding="utf-8").read() if os.path.isfile(reponse) else "")
    infos = {"agent": agent, "duree_s": duree, **bilan(agent, export, r.stderr + r.stdout)}
  ligne = "\n\nAGENT " + json.dumps(infos, ensure_ascii=False) + pied(joints)
  if r.returncode != 0:
    ecrire(out, f"ERREUR code {r.returncode} : " + (r.stderr or r.stdout)[-600:].strip() + ligne)
    sys.exit(2)
  if not texte.strip():
    ecrire(out, "(RÉPONSE VIDE : relecture non effectuée)" + ligne)
    sys.exit(2)
  ecrire(out, texte.strip() + ligne)


if __name__ == "__main__":
  main()
