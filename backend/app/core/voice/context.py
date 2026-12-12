from pydantic import ValidationError

from app.models import User
from app.schemas import ContextDocument, ContextField, ContextSection

# Dokument startowy: obiekty z bazy plus puste pola do uzupełnienia. Puste pola i sekcje nie trafiają
# do promptu, więc dopóki właściciel ich nie wypełni, asystent dostaje tylko obiekty i pokoje.
DEFAULT_CONTEXT = ContextDocument(
    sections=[
        ContextSection(kind="locations", title="Obsługiwane obiekty"),
        ContextSection(
            kind="fields",
            title="Pobyt",
            items=[
                ContextField(label="Zameldowanie"),
                ContextField(label="Wymeldowanie"),
                ContextField(label="Śniadanie"),
                ContextField(label="Parking"),
                ContextField(label="Zwierzęta"),
            ],
        ),
        ContextSection(kind="text", title="Dodatkowe informacje"),
    ]
)


def load_context(user: User | None) -> ContextDocument:
    if not user or not user.assistant_context:
        return DEFAULT_CONTEXT
    try:
        return ContextDocument.model_validate_json(user.assistant_context)
    except ValidationError:
        # Zapis sprzed zmiany schematu - lepiej wrócić do domyślnego niż zerwać rozmowę.
        return DEFAULT_CONTEXT
