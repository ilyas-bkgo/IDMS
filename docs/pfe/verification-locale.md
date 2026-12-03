# Vérification locale du PFE

## Vérification de la correction des citations

Le 3 décembre 2026, le code du commit `1a6533dd876337f53cf9ded1cbf156116fb2d33b` a été vérifié avec `backend/.venv/bin/python -m pytest -q`. **91 tests réussis en 32,46 s**, avec un avertissement de dépréciation de Starlette concernant `TestClient` et `httpx`.

Avant la correction, les 10 essais de la question française sur le contrat fictif ont renvoyé une réponse vide. La citation proposée commençait par « Le préavis » alors que le passage disait « le préavis ». Cette majuscule était la seule différence de caractères dans les 10 comparaisons.

Après la correction, trois séries de dix appels à `/api/ask` ont été réalisées avec le contrat fictif sélectionné, une base PostgreSQL temporaire et les modèles locaux `qwen3:4b-instruct` et `embeddinggemma:latest`. Le statut HTTP était 200 pour les 30 appels.

| Question | Réponse non vide | Citation vérifiée en page 2 | Délai indiqué de 37 jours | Durée min.–max. |
| --- | ---: | ---: | ---: | ---: |
| Quel est le délai de préavis obligatoire pour résilier le contrat ? | 10/10 | 10/10 | 10/10 | 5,90–7,17 s |
| ما مدة الإشعار المسبق اللازمة لإنهاء العقد؟ | 10/10 | 10/10 | 10/10 | 7,34–15,67 s |
| Quelle est la masse de Neptune ? | 0/10 | 0/10 | — | 1,83–5,19 s |

Pour Neptune, IDMS s’est abstenu dans les dix essais. Aucune citation et aucun passage de repli n’ont été affichés. Le test d’intégration vérifie séparément que le repli après rejet d’une citation reprend le classement de la recherche avec les mêmes droits d’accès.

Les essais ont été exécutés le 3 décembre 2026 sur le code du commit `f23041f`. Ils utilisent des bases PostgreSQL temporaires et un contrat fictif. La bibliothèque habituelle n’a pas été utilisée. Le code a été cloné dans un répertoire temporaire. L’environnement Python déjà installé sur la machine a servi à exécuter les tests. Un second clone a été construit et démarré avec Docker Compose dans un projet isolé.

## Fonctionnement de l’application

| Vérification | Résultat |
| --- | --- |
| Démarrage Docker depuis un clone frais | L’image a été construite, la migration `0009_dossier_status` est active et la page d’accueil ainsi que le module JavaScript répondent en HTTP 200. |
| Préparation du clone | Migration d’une base vide, création d’un compte fictif et indexation d’un PDF de deux pages réussies. |
| Isolation d’un dossier | Avant l’affectation, le collaborateur ne voit pas le PDF. Son URL directe et les requêtes de recherche ou de question ciblant ce PDF répondent `404`. Après l’affectation, le PDF s’ouvre. |
| Confidentialité du journal | Les événements de recherche sont présents dans le journal. Le détail renvoyé pour ces événements est vide. |
| Redémarrage | Le même PDF reste accessible après un nouveau démarrage de l’application de test. |
| Tests automatisés | 76 tests réussis sur PostgreSQL temporaire. Les tests qui isolent la logique applicative peuvent simuler les réponses d’Ollama. |
| Sauvegarde et restauration | Dump PostgreSQL et archive des PDF restaurés dans une autre base et un autre répertoire. La recherche retrouve la page 2. L’API renvoie l’aperçu en HTTP 200 et le PDF restauré a la même empreinte SHA-256 que l’original. |

## Essais avec les modèles locaux sur le contrat fictif

Ces essais utilisent les modèles `embeddinggemma:latest` et `qwen3:4b-instruct`. Les durées correspondent à des mesures individuelles sur cette machine et incluent l’appel à l’API.

| Essai | Résultat | Durée |
| --- | --- | --- |
| Recherche du délai en français | Page 2 classée première. | 0,18 s |
| Question en français | 37 jours calendaires, page 2. | 21,35 s |
| Question en arabe | 37 jours calendaires, réponse en arabe, page 2. | 70,54 s |
| Question hors corpus sur Neptune | Aucune réponse ni citation proposée. | 7,81 s |
| Question en français après restauration | 37 jours calendaires, page 2. L’aperçu de la citation est accessible et le texte de la page contient la clause attendue. | 9,97 s |

[Reproduire la sauvegarde et la restauration](sauvegarde-restauration.md)

## Nouveau passage du benchmark des fiches SQL et Merise

La [procédure de référence](../../evaluation/README.md#worksheet-evaluation-baseline) a été exécutée sur les deux fiches d’exercices et une version image de la page 1 de Merise. Les temps incluent le traitement de chaque requête et dépendent notamment du chargement des modèles.

| Essai | Résultat observé | Durée |
| --- | --- | --- |
| Recherche de la coopérative | Page 1 de Merise classée première et passage attendu retrouvé. | 0,13 s |
| Comptage dans la fiche SQL | 12 énoncés, pages 2 et 3. | 0,06 s |
| Vue d’ensemble de la bibliothèque | Deux documents indexés et les comptages attendus. | 0,16 s |
| Recherche après OCR | Page 1 détectée comme numérisée. Cinq passages indexés et passage attendu retrouvé. | 0,17 s |
| Question SSMS à l’échelle de la bibliothèque | SQL Server Management Studio, cité à la page 1 de la fiche SQL. | 101,64 s |
| Question SQL couvrant plusieurs pages | LEFT JOIN et ROLLBACK, avec les pages 2 et 3. | 94,92 s |
| Résumé avec comptage de la fiche SQL | Les thèmes attendus figurent dans le résumé et le total indiqué est de 12 énoncés. | 0,03 s |
| Question hors corpus sur Neptune | Aucune réponse et aucune citation. | 41,03 s |

Les huit scénarios du benchmark ont passé leurs critères. La question SSMS à l’échelle de la bibliothèque et le comptage combiné n’ont pas reproduit les anciens échecs. Une vérification complémentaire avec la fiche SQL sélectionnée a également renvoyé **SQL Server Management Studio (SSMS)** et cité la **page 1**, en **98,78 s**.

Le comptage des énoncés structurés suit les règles de l’application. Les durées des réponses générées varient selon la question, le contexte fourni au modèle et l’état de chargement du modèle. Ces mesures décrivent ce corpus et cette machine.
