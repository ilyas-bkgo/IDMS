# Démonstration PFE sur des textes publics marocains

Essais réalisés le 3 décembre 2026 sur l’instance IDMS de la machine, avec sa base PostgreSQL habituelle et Ollama local. Le dossier de démonstration est `DEMO-PFE-MA-20261203`. Aucun document client n’a été sélectionné pour les questions.

Le service utilise `embeddinggemma:latest` et `qwen3:4b-instruct`. La configuration OCR du conteneur est `ara+fra+eng`. La page numérisée a été indexée par IDMS comme page OCR et le texte indexé contient les termes arabes attendus `السيادة` et `المملكة`.

## Corpus et correspondance des pages

| Support | Utilisation dans IDMS |
| --- | --- |
| [Constitution du Maroc, édition arabe de 2011, Secrétariat général du gouvernement](https://www.sgg.gov.ma/Portals/1/lois/constitution_2011_Ar.pdf#page=7) | La page 7 du PDF officiel a été importée comme extrait d’une page. Une citation « Page 1 » dans IDMS correspond donc à la page 7 du PDF officiel. |
| [Loi n° 53-95 instituant des juridictions de commerce, ministère de la Justice](https://adala.justice.gov.ma/api/uploads/2024/12/30/dahir%20n%C2%B0%201-97-65%20portant%20promulgation%20de%20la%20loi%20n%C2%B0%2053-95%20instituant%20des%20j.._-1735568793344.pdf#page=5) | La version française de la loi déjà présente dans IDMS a été utilisée. L’article 5 sert à contrôler la réponse sur les contrats commerciaux. |

## Contrôle des rôles

| Étape | Résultat observé |
| --- | --- |
| Administrateur connecté | Création du dossier de démonstration et import du PDF public arabe. |
| Employé de test avant affectation | Le PDF est absent de sa liste. L’ouverture directe, la recherche et la question ciblée renvoient HTTP `404`. Le journal d’administration renvoie HTTP `403`. |
| Employé de test après affectation | Le PDF devient visible et s’ouvre en HTTP `200`. La recherche ciblée renvoie la page 1. Le journal d’administration reste interdit en HTTP `403`. |
| Employé désactivé après le test | L’administration affiche le compte comme inactif. Une nouvelle tentative de connexion renvoie HTTP `401`. |
| Journal ouvert par l’administrateur | Le filtre des questions du compte de test est disponible. Le tableau affiche la date, l’utilisateur, l’action et le document ou dossier. |

## Questions et citations

| Profil et document | Question | Résultat observé |
| --- | --- | --- |
| Administrateur, loi n° 53-95 | Selon l’article 5, les tribunaux de commerce sont-ils compétents pour les actions relatives aux contrats commerciaux ? | Oui. Citation vers la page 5 du PDF et aperçu chargé dans IDMS. |
| Administrateur, loi n° 53-95 | D’après ce PDF, quel est le rayon de la planète Neptune en kilomètres ? | L’interface signale une absence de réponse et aucune citation n’est présentée. |
| Administrateur, Constitution édition arabe, premier extrait avec couche OCR externe | لمن تعود السيادة، وكيف تُمارس مباشرة وبصفة غير مباشرة حسب الفصل الثاني من دستور 2011؟ | Aucune réponse ni citation. L’extraction du texte du PDF montre que des lignes arabes ont été inversées dans cette couche. |
| Employé, premier extrait avec couche OCR externe | ما هو شعار المملكة حسب الفصل الرابع؟ | La recherche retrouve la page 1. La question renvoie une réponse vide malgré un HTTP `200`. |
| Administrateur, scan original traité par IDMS | لمن تعود السيادة، وكيف تُمارس مباشرة وبصفة غير مباشرة حسب الفصل الثاني من دستور 2011؟ | Le texte est indexé, mais la génération a été tronquée deux fois. L’application demande de poser une question plus ciblée. |
| Employé, scan original traité par IDMS | ما هو شعار المملكة حسب الفصل الرابع؟ | La recherche retrouve la page 1. La réponse cite cette page mais confond le drapeau avec la devise et transcrit mal la devise. Réponse incorrecte. |
| Administrateur, scan original traité par IDMS | ما لون علم المملكة حسب الفصل الرابع؟ | Rouge, en arabe. Citation vers la page 1 de l’extrait. L’aperçu a chargé la page du scan dans le navigateur. |

## Limite rencontrée

Une couche OCR arabe peut paraître correcte dans le lecteur PDF alors que l’extraction des caractères produit des lignes dans le mauvais ordre. L’ancien extrait doté d’une couche externe et la page originale numérisée ont été traités séparément pour comparer leurs résultats. La réussite de l’indexation n’est donc pas une preuve que le texte est exploitable par le modèle.

La citation de la page attendue ne garantit pas l’exactitude de la réponse. Le test sur la devise montre la nécessité de vérifier le contenu de la page. Les résultats portent sur les éditions et pages citées.

## Déroulé pour la soutenance

1. Juste avant le passage, poser la question française une fois pour précharger les modèles locaux et vérifier la réponse et sa citation. Garder l’application ouverte et préparer le [GIF de secours sur le contrat fictif](../demo/idms-demo.gif). Le temps d’attente y a été raccourci. Si la répétition renvoie une réponse vide, montrer la recherche de passages en direct, puis utiliser le GIF pour présenter le parcours de vérification d’une citation.
2. Commencer en français. Dans la loi n° 53-95, poser la question sur les contrats commerciaux, puis ouvrir la citation de la page 5 et montrer le passage de l’article 5.
3. Montrer le statut prêt de `DEMO-Constitution-AR-page-7-scan.pdf` et la présence d’une page OCR. Si le temps le permet, poser **ما لون علم المملكة حسب الفصل الرابع؟**, puis ouvrir la page 1 citée, qui correspond à la page 7 du PDF officiel. L’essai précédent sur le contrat fictif avait pris 70,54 s en arabe et 21,35 s en français. Réserver la génération en direct en arabe à la fin de la démo.
4. Présenter les résultats d’accès avant et après affectation du compte fictif. Le compte utilisé lors des essais est désormais désactivé. Si une génération bloque le déroulé, basculer vers le GIF et commenter le passage de la réponse à sa page source.

[Résultats des essais locaux du PFE](verification-locale.md)

## Nouvelle vérification après correction

Sur l’instance habituelle, l’action **Réindexer avec l’OCR arabe** a remplacé la couche de texte du premier extrait. La recherche utilise désormais le texte produit par l’OCR arabe. Après cette réindexation, la question sur la souveraineté indique que celle-ci appartient à la Nation, exercée directement par référendum et indirectement par ses représentants. L’extrait affiché correspond au passage cité et l’aperçu de la page s’ouvre dans le navigateur.

Un essai complémentaire avec les modèles locaux et l’OCR arabe a retrouvé la couleur du drapeau et la devise, et a renvoyé un résultat vide pour la question sur Neptune. Les réponses arabes fondées sur des sources arabes affichent désormais les extraits vérifiés. Cette vérification garantit que le texte cité figure dans le passage, et la pertinence de l’extrait reste à contrôler.
