# How the frontend talks to FastAPI

```mermaid
flowchart TD
    HTML[FastAPI serves index.html and static files]
    JS[Browser loads app.js and registers handlers]
    USER([User opens the library])
    LIB[library.js asks for documents]
    HTTP[api.js sends GET /api/documents]
    ROUTE[FastAPI matches the method and URL]
    SESSION{Valid session?}
    DENIED[401 Sign in required]
    QUERY[Query documents visible to the user]
    JSON[Return JSON with security headers]
    UI[library.js renders the document rows]
    HTML --> JS --> USER --> LIB --> HTTP --> ROUTE --> SESSION
    SESSION -->|No| DENIED
    SESSION -->|Yes| QUERY --> JSON --> UI
```

The frontend calls relative URLs such as `/api/documents`. The browser sends these requests to the same server that served the page. For login, `auth.js` sends `POST /api/login`. FastAPI sets the `idms_session` cookie, and the browser includes it on later same-origin requests.

FastAPI dependencies check the session before a protected handler runs. Depending on the route, they also check the user's role or whether a password change is required. The HTTP middleware wraps the request and adds security headers to the response.

[JavaScript entry point](../../frontend/app.js) · [Fetch helper](../../frontend/api.js) · [Routes and middleware](../../backend/main.py) · [Session checks](../../backend/auth.py)
