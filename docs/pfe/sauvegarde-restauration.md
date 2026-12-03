# Répétition de sauvegarde et de restauration

## À quoi sert cet exercice ?

L’exercice vérifie qu’IDMS peut reprendre après une perte de sa base ou de ses fichiers. La sauvegarde PostgreSQL contient les comptes, les droits, les dossiers, les passages et leurs vecteurs. L’archive des PDF contient les pages originales. Une recherche peut encore retrouver un passage si seule la base est restaurée, mais la citation ne peut ouvrir sa page sans le PDF correspondant.

La preuve attendue est un parcours complet depuis une bibliothèque restaurée séparément. Il faut se connecter, retrouver un passage, puis ouvrir sa citation et vérifier le contenu de la page.

## Ce qui est sauvegardé et restauré

```mermaid
flowchart LR
    S[(Base de test source)] -->|pg_dump| D[library.dump]
    P[PDF fictifs de la source] -->|tar| T[pdfs.tar.gz]
    D -->|pg_restore| R[(Nouvelle base de test)]
    T -->|Extraction| F[Nouveau répertoire de fichiers]
    R --> A[IDMS restauré sur le port 8001]
    F --> A
    A --> U([Recherche puis ouverture de la page citée])
```

## Procédure manuelle avec une bibliothèque fictive

Les commandes suivantes supposent que PostgreSQL fonctionne, que `.env` est configuré et que l’environnement Python du projet est installé. Lancez-les depuis la racine du projet. Elles créent des bases distinctes dans le service PostgreSQL, avec des noms générés pour cet exercice. L’instance habituelle peut rester sur le port 8000.

### 1. Préparer la bibliothèque source

```bash
umask 077
run_dir=$(mktemp -d /tmp/idms-pfe.XXXXXX)
source_db="idms_pfe_source_$(date +%s)"
restore_db="idms_pfe_restore_$(date +%s)"

docker compose exec -T db createdb -U idms "$source_db" &&
IDMS_DB_NAME="$source_db" backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head &&
IDMS_DB_NAME="$source_db" backend/.venv/bin/python backend/manage.py create-admin \
  --email demo@example.invalid --name "Administrateur fictif" &&
backend/.venv/bin/python evaluation/make_demo_pdf.py "$run_dir/contrat-fictif.pdf" &&
IDMS_DB_NAME="$source_db" IDMS_DATA_DIR="$run_dir/source" \
  backend/.venv/bin/python -m uvicorn --app-dir backend main:app \
  --host 127.0.0.1 --port 8002 --no-proxy-headers
```

Ouvrez [la bibliothèque source](http://127.0.0.1:8002/) dans un profil de navigateur dédié, connectez-vous et importez `contrat-fictif.pdf`. Attendez que le PDF soit prêt. Ollama doit fonctionner pour l’indexation. Arrêtez ce serveur de test avec **Ctrl+C** avant la sauvegarde pour obtenir une copie cohérente de la base et des fichiers. Gardez le même terminal pour conserver les variables.

### 2. Sauvegarder puis restaurer les deux éléments

```bash
docker compose exec -T db pg_dump -U idms -d "$source_db" -Fc > "$run_dir/library.dump" &&
tar -czf "$run_dir/pdfs.tar.gz" -C "$run_dir/source" pdfs &&
docker compose exec -T db pg_restore --list < "$run_dir/library.dump" &&
docker compose exec -T db createdb -U idms "$restore_db" &&
docker compose exec -T db pg_restore -U idms --exit-on-error -d "$restore_db" \
  < "$run_dir/library.dump" &&
mkdir "$run_dir/restored" &&
tar -xzf "$run_dir/pdfs.tar.gz" -C "$run_dir/restored" &&
IDMS_DB_NAME="$restore_db" backend/.venv/bin/python -m alembic -c backend/alembic.ini upgrade head
```

Continuez uniquement si les commandes réussissent. `pg_restore --list` vérifie la lecture du catalogue de l’archive. La restauration suivie du test dans le navigateur vérifie que la sauvegarde est utilisable.

### 3. Ouvrir une citation dans l’instance restaurée

```bash
IDMS_DB_NAME="$restore_db" IDMS_DATA_DIR="$run_dir/restored" \
  backend/.venv/bin/python -m uvicorn --app-dir backend main:app \
  --host 127.0.0.1 --port 8001 --no-proxy-headers
```

Ouvrez [la bibliothèque restaurée](http://127.0.0.1:8001/) dans un profil de navigateur séparé. Connectez-vous avec le compte fictif d’origine. Dans le PDF restauré, demandez **« Quel est le délai de préavis obligatoire pour résilier le contrat ? »**. Le résultat attendu est **37 jours calendaires**, avec une citation vers la **page 2**. Ouvrez la citation et vérifiez l’article 6 dans l’aperçu. Vérifiez aussi la recherche de passages afin de distinguer une erreur d’accès au document d’une erreur de réponse du modèle.

Les sauvegardes de vraies bibliothèques contiennent des données confidentielles, notamment les passages et les comptes. Conservez le dump et l’archive PDF ensemble dans un emplacement à accès restreint. L’exercice de PFE utilise des données fictives.

[Procédure de sauvegarde du projet](../../README.md#back-up-the-library) · [Générateur du PDF fictif](../../evaluation/make_demo_pdf.py)
