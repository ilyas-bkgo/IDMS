"""Dossier membership takes precedence over standalone visibility rules."""

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from auth import CurrentUser
from models import Department, Document, Dossier, DossierMember, RestrictedAccess, User, UserDepartment
from permissions import visible_documents
from temporary_database import temporary_database


def test_dossier_visibility_overrides_all_document_confidentiality_levels():
    with temporary_database() as url:
        engine = create_engine(url)
        try:
            with Session(engine) as db, db.begin():
                department = Department(name="Litigation")
                users = {
                    name: User(name=name, email=f"{name}@example.invalid", role=role, password_hash="unused")
                    for name, role in (("admin", "admin"), ("assigned", "employee"), ("colleague", "manager"))
                }
                db.add_all([department, *users.values()])
                db.flush()
                dossier = Dossier(reference="CASE-1", title="Fictional case",
                                  department_id=department.id, created_by=users["admin"].id)
                db.add(dossier)
                db.flush()
                db.add_all([
                    DossierMember(dossier_id=dossier.id, user_id=users["assigned"].id),
                    UserDepartment(department_id=department.id, user_id=users["colleague"].id),
                ])
                levels = ("company", "department", "restricted")
                for scope, dossier_id in (("dossier", dossier.id), ("standalone", None)):
                    for level in levels:
                        identifier = f"{scope}-{level}"
                        db.add(Document(id=identifier, name=f"{identifier}.pdf", pages=1, ocr_pages="[]",
                                        embedding_model="embeddinggemma:latest", department_id=department.id,
                                        dossier_id=dossier_id, confidentiality=level))
                db.flush()
                db.add_all(RestrictedAccess(document_id=f"{scope}-restricted", user_id=users["colleague"].id)
                           for scope in ("dossier", "standalone"))
                db.flush()

                def visible(name):
                    user = CurrentUser.model_validate(users[name], from_attributes=True)
                    return set(db.scalars(visible_documents(user)))

                standalone = {f"standalone-{level}" for level in levels}
                inside = {f"dossier-{level}" for level in levels}
                assert visible("admin") == inside | standalone
                assert visible("assigned") == inside | {"standalone-company"}
                assert visible("colleague") == standalone
        finally:
            engine.dispose()
