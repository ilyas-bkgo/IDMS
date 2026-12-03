# Problématique du PFE

## Titre proposé

**Conception et réalisation d’un système local de gestion et de recherche documentaire pour un cabinet d’avocats**

## Contexte

Un cabinet d’avocats conserve des contrats, des pièces de procédure et des documents administratifs sous forme de fichiers PDF. Le personnel doit retrouver des informations précises dans ces documents, parfois numérisés, puis vérifier leur origine avant de les réutiliser. Un classement par dossier facilite l’organisation, mais il ne permet pas toujours de retrouver rapidement une clause, notamment lorsque la recherche est formulée avec des termes différents de ceux du document.

La recherche doit aussi respecter la confidentialité des dossiers. Un collaborateur ne doit pouvoir consulter que les documents autorisés, que ce soit en ouvrant un PDF, en recherchant un passage ou en posant une question à un assistant. Enfin, lorsqu’une réponse est proposée, la page source doit rester accessible afin que l’utilisateur puisse contrôler le contexte et la formulation d’origine.

## Question centrale

**Comment concevoir et évaluer un système de gestion documentaire hébergé localement qui permette aux membres d’un cabinet d’avocats de rechercher des informations dans des PDF, y compris des documents numérisés, et d’obtenir des réponses vérifiables par citation de page, tout en respectant leurs droits d’accès aux dossiers ?**

## Objectifs

1. Organiser les PDF par dossier et gérer l’accès selon les rôles et les affectations.
2. Extraire le texte des PDF et utiliser la reconnaissance optique de caractères (OCR) sur les pages numérisées prises en charge.
3. Combiner la recherche par mots-clés et la similarité sémantique pour retrouver des passages dans le périmètre autorisé.
4. Produire des réponses accompagnées de références aux pages sources et signaler les cas où les éléments disponibles sont insuffisants.
5. Évaluer le système sur des documents fictifs en mesurant la pertinence des passages, la validité des citations, le temps de réponse et l’isolation des dossiers.

## Périmètre et critères d’évaluation

IDMS est conçu pour une petite bibliothèque locale. Les PDF, les passages indexés et les traitements des modèles restent sur la machine. Les résultats sont évalués à partir de questions préparées et de pages sources attendues. Une citation est jugée correcte lorsque le passage affiché permet effectivement de vérifier la réponse. L’utilisateur conserve la responsabilité d’interpréter les documents et de vérifier les réponses proposées.

[Architecture du projet](../architecture/docker.md) · [Protocole d’évaluation](../../evaluation/README.md)
