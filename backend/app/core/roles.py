from typing import Literal

ADMINISTRATOR = "administrator"
CLIENT = "client"
ROOM_CLEANER = "room_cleaner"
# Pracownik gabinetu: widzi system pracodawcy (users.employer_id), ale niczego w nim nie zmienia.
DOCTOR = "doctor"
# Administrator całego systemu: widzi przegląd wszystkich kont i zarządza środowiskiem pokazowym.
# Nie zarządza własnymi obiektami i nie da się go nadać z panelu administratora - tylko poleceniem
# `uv run python -m app.cli create-system-admin` (app/cli.py).
SYSTEM_ADMIN = "system_admin"
# Stałe konto administratora systemu, zakładane przy starcie serwera (app/core/system_admin.py,
# hasło z SYSTEM_ADMIN_PASSWORD). Tego adresu nie da się zarejestrować ani nadać w panelu.
SYSTEM_ADMIN_EMAIL = "app.admin@trainme.pl"


def is_reserved_email(email: str) -> bool:
    return email.strip().lower() == SYSTEM_ADMIN_EMAIL


Role = Literal["administrator", "client", "room_cleaner", "doctor", "system_admin"]
# Role, które administrator może nadawać w swoim panelu.
AssignableRole = Literal["administrator", "client", "room_cleaner", "doctor"]

# Role zarządzające własnymi obiektami (lokalizacje, asystenci, rezerwacje).
MANAGER_ROLES = (ADMINISTRATOR, CLIENT)
# Role z dostępem do widoku sprzątania.
CLEANING_ROLES = (ADMINISTRATOR, ROOM_CLEANER)
# Role pracowników - działają na danych konta wskazanego w users.employer_id.
EMPLOYEE_ROLES = (ROOM_CLEANER, DOCTOR)
