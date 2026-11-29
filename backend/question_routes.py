"""Answer selected document metadata questions in the question's language."""

import re
import unicodedata

from fastapi import HTTPException

import storage


PATTERNS = {
    "en": (
        r"how many pages (?:are in this (?:pdf|document)|does this (?:pdf|document) have)",
        r"(?:what is (?:the confidentiality(?: level)? of this (?:document|pdf)|"
        r"this (?:document|pdf)'s confidentiality(?: level)?)|"
        r"who can (?:access|read|open) this (?:document|pdf)|"
        r"is this (?:document|pdf) (?:restricted|company-wide|department-only|"
        r"accessible to (?:the )?(?:whole company|(?:its|the) department)(?: or (?:its|the)?\s*department)?(?: or restricted)?))",
    ),
    "fr": (
        r"(?:combien de pages (?:contient|a|fait) ce (?:pdf|document)|"
        r"combien de pages (?:y a-t-il |y a t il )?dans ce (?:pdf|document)|"
        r"ce (?:pdf|document) (?:contient|a|fait) combien de pages|"
        r"(?:quel est le |le )?nombre de pages (?:de|dans) ce (?:pdf|document))",
        r"(?:quel est le niveau de confidentialite de ce (?:pdf|document)|"
        r"(?:quelle est la )?confidentialite de ce (?:pdf|document)|"
        r"qui peut (?:(?:consulter|ouvrir|lire) ce (?:pdf|document)|acceder a ce (?:pdf|document))|"
        r"ce (?:pdf|document) est(?:-il| il)? (?:confidentiel|restreint))",
    ),
    "ar": (
        r"(?:(?:ما |كم (?:هو )?)?عدد صفحات (?:هذا |هذه )?(?:المستند|الملف|الوثيقة|ملف pdf|pdf)|"
        r"كم صفحة (?:في |يحتوي عليها )?(?:هذا )?(?:المستند|الملف|الوثيقة|ملف pdf|pdf)|"
        r"كم صفحة (?:في |تحتوي عليها )?هذه الوثيقة)",
        r"(?:(?:ما (?:هو |هي )?)?(?:مستوى |درجة )?سرية (?:هذا (?:المستند|الملف)|هذه الوثيقة)|"
        r"من (?:(?:يمكنه|يستطيع) (?:فتح |قراءة |الوصول الى |الاطلاع على )|له حق الوصول الى )"
        r"(?:هذا (?:المستند|الملف)|هذه الوثيقة)|"
        r"هل (?:هذا (?:المستند|الملف)|هذه الوثيقة) (?:سري|سرية|مقيد|مقيدة))",
    ),
}

PAGE_ANSWERS = {
    "en": ("This pdf has {pages} page.", "This pdf has {pages} pages."),
    "fr": ("Ce PDF contient {pages} page.", "Ce PDF contient {pages} pages."),
    "ar": ("عدد صفحات هذا المستند: {pages}.", "عدد صفحات هذا المستند: {pages}."),
}

ACCESS_ANSWERS = {
    "en": {
        "dossier": "Dossier access. Only admins and members of this dossier can open this PDF.",
        "company": "Company-wide. Any signed-in user can access this PDF.",
        "department": "Department only. Members of {department} and admins can access this PDF.",
        "no_department": "Department only. This PDF has no assigned department, so only admins can access it.",
        "restricted": "Restricted. Only admins and users explicitly granted access can open this PDF.",
    },
    "fr": {
        "dossier": "Accès par dossier. Seuls les administrateurs et les membres de ce dossier peuvent ouvrir ce PDF.",
        "company": "Tout le cabinet. Toute personne connectée peut ouvrir ce PDF.",
        "department": "Service uniquement. Les membres du service {department} et les administrateurs peuvent ouvrir ce PDF.",
        "no_department": "Service uniquement. Ce PDF n’est rattaché à aucun service. Seuls les administrateurs peuvent l’ouvrir.",
        "restricted": "Accès restreint. Seuls les administrateurs et les personnes autorisées peuvent ouvrir ce PDF.",
    },
    "ar": {
        "dossier": "الوصول عبر ملف القضية. يمكن فقط للمسؤولين وأعضاء هذا الملف فتح المستند.",
        "company": "متاح لكل المكتب. يمكن لأي مستخدم مسجل الدخول فتح المستند.",
        "department": "متاح للقسم فقط. يمكن لأعضاء قسم {department} والمسؤولين فتح المستند.",
        "no_department": "المستند غير مرتبط بأي قسم. يمكن للمسؤولين فقط فتحه.",
        "restricted": "وصول مقيّد. يمكن فقط للمسؤولين والمستخدمين المصرّح لهم فتح المستند.",
    },
}


def answer_metadata(question: str, document_id: str, user) -> dict | None:
    # Ignore accents and Arabic vowel marks only when matching the question.
    normalized = unicodedata.normalize("NFKD", question.casefold().replace("’", "'"))
    normalized = " ".join("".join(char for char in normalized if not unicodedata.combining(char)).split())
    normalized = normalized.rstrip(" ?؟.!")

    for language, (pages_pattern, access_pattern) in PATTERNS.items():
        if re.fullmatch(pages_pattern, normalized):
            pages = storage.document_page_count(document_id, user)
            if pages is None:
                raise HTTPException(404, "Document not found.")
            singular, plural = PAGE_ANSWERS[language]
            return {"answer": (singular if pages == 1 else plural).format(pages=pages), "sources": []}
        if re.fullmatch(access_pattern, normalized):
            documents = storage.list_documents(user, document_id=document_id)
            if not documents:
                raise HTTPException(404, "Document not found.")
            document = documents[0]
            level = document["confidentiality"]
            department = document["department_name"]
            if document["dossier_id"] is not None:
                level = "dossier"
            elif level == "department" and not department:
                level = "no_department"
            return {"answer": ACCESS_ANSWERS[language][level].format(department=department), "sources": []}
    return None
