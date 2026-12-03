# Diagrammes UML d’IDMS

## 1. Cas d’utilisation

Les acteurs sont représentés à l’extérieur de la frontière du système. Les actions communes sont regroupées sous « Utilisateur autorisé ». Les droits de gestion dépendent du rôle et du dossier. Le [fichier PlantUML](cas-utilisation.puml) permet aussi d’exporter le diagramme avec la notation UML des acteurs et des cas d’utilisation.

```mermaid
flowchart LR
    EMP["« acteur »<br/>Collaborateur"]
    RESP["« acteur »<br/>Responsable"]
    ADM["« acteur »<br/>Administrateur"]
    USER["« acteur »<br/>Utilisateur autorisé"]
    subgraph IDMS["Système IDMS"]
      AUTH([S’authentifier])
      READ([Consulter les PDF autorisés])
      SEARCH([Rechercher des passages])
      ASK([Poser une question])
      CITE([Ouvrir une page citée])
      MANAGE([Gérer les documents et dossiers autorisés])
      ADMIN([Administrer les comptes et services])
      AUDIT([Consulter le journal d’activité])
    end
    EMP --> USER
    RESP --> USER
    ADM --> USER
    USER --- AUTH
    USER --- READ
    USER --- SEARCH
    USER --- ASK
    USER --- CITE
    RESP --- MANAGE
    ADM --- MANAGE
    ADM --- ADMIN
    ADM --- AUDIT
```

## 2. Classes du domaine documentaire

Les classes reprennent les noms du code. Les cardinalités indiquent les relations stockées en base. `DossierMember`, `UserDepartment` et `RestrictedAccess` représentent les tables d’association. Le journal conserve les identifiants des documents et dossiers pour l’historique, même après leur suppression.

```mermaid
classDiagram
    class User {
        +int id
        +str email
        +str role
        +bool is_active
    }
    class Department {
        +int id
        +str name
    }
    class UserDepartment {
        +int user_id
        +int department_id
    }
    class Dossier {
        +int id
        +str reference
        +str title
        +str status
    }
    class DossierMember {
        +int dossier_id
        +int user_id
    }
    class Document {
        +str id
        +str name
        +int pages
        +str status
        +str confidentiality
    }
    class Passage {
        +int id
        +int page
        +str text
        +vector vector
    }
    class RestrictedAccess {
        +str document_id
        +int user_id
    }
    class Session {
        +int id
        +datetime expires_at
    }
    class AuditLog {
        +int id
        +str action
        +datetime created_at
    }

    User "1" -- "0..*" UserDepartment
    Department "1" -- "0..*" UserDepartment
    Department "1" -- "0..*" Dossier : rattache
    User "1" -- "0..*" Dossier : crée
    Dossier "1" -- "0..*" DossierMember
    User "1" -- "0..*" DossierMember
    Dossier "0..1" -- "0..*" Document : contient
    Department "0..1" -- "0..*" Document : rattache
    User "0..1" -- "0..*" Document : importe
    Document "1" -- "0..*" Passage : indexe
    Document "1" -- "0..*" RestrictedAccess
    User "1" -- "0..*" RestrictedAccess
    User "1" -- "0..*" Session
    User "0..1" -- "0..*" AuditLog : associé à
```

## 3. Séquence de question-réponse avec citation

Ce scénario suit une question qui utilise la recherche hybride. Le backend peut aussi répondre directement à certaines questions de métadonnées ou lire les passages d’un PDF court sélectionné.

```mermaid
sequenceDiagram
    actor U as Utilisateur
    participant B as Navigateur
    participant A as FastAPI
    participant P as PostgreSQL et pgvector
    participant O as Ollama
    U->>B: Saisit une question
    B->>A: POST /api/ask avec le cookie de session
    A->>P: Vérifie la session et le périmètre demandé
    alt Requête autorisée
        A->>O: Calcule le vecteur de la question
        O-->>A: Vecteur
        A->>P: Filtre les passages autorisés puis les classe
        P-->>A: Passages classés avec leurs pages
        A->>O: Demande une réponse fondée sur les passages
        O-->>A: Réponse et références aux passages
        A-->>B: Réponse et sources vérifiées ou résultat sans réponse
        opt L’utilisateur ouvre une citation
            U->>B: Sélectionne la page source
            B->>A: Demande un aperçu ou le PDF
            A->>P: Vérifie à nouveau la visibilité du document
            A-->>B: Renvoie le fichier ou l’aperçu autorisé
        end
    else Session invalide ou périmètre interdit
        A-->>B: Renvoie une erreur HTTP
    end
```

Les références de passage renvoyées par le modèle sont rapprochées des passages fournis. La vérification du sens de la réponse exige de lire la page citée.

[Modèles SQLAlchemy](../../backend/models.py) · [Contrôles d’accès](../../backend/permissions.py) · [Routes FastAPI](../../backend/main.py)
