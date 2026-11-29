"""Write bounded audit entries in the caller's database transaction."""

from models import AuditLog


def record(db, action, *, user_id=None, document_id=None, dossier_id=None, detail=""):
    db.add(AuditLog(
        user_id=user_id, action=action, document_id=document_id, dossier_id=dossier_id,
        detail=detail[:80].replace("\x00", ""),
    ))
