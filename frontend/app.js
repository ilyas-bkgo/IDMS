// Browser entry point. Set up each feature before checking for an existing session.

import { bindAccount } from "./account.js";
import { bindAdministration } from "./admin.js";
import { api } from "./api.js";
import { initAppearance } from "./appearance.js";
import { bindAssistant } from "./assistant.js";
import { bindAuth, clearSession, startSession } from "./auth.js";
import { bindDossiers } from "./dossiers.js";
import { t } from "./i18n.js";
import { bindLibrary } from "./library.js";
import { bindPdfPreview } from "./pdf-preview.js";
import { state } from "./state.js";
import { renderStaticIcons, report } from "./ui.js";
import { bindWorkspace } from "./workspace.js";

renderStaticIcons();
bindPdfPreview();
bindAssistant();
bindWorkspace();
bindAuth();
bindLibrary();
bindAdministration();
bindAccount();
initAppearance();
bindDossiers();

// GET /api/me → backend/auth.py: me(). Use the session cookie to check whether the user is already signed in.
api("/api/me", undefined, false)
  .then(startSession)
  .catch(error => {
    if (!state.user) clearSession(error.status === 401 ? "" : t(error.message));
    else report(error, "app-status");
  });
