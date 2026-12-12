"""Błędy logiki aplikacji. Kod w core zgłasza je zamiast błędów HTTP, a na odpowiedź HTTP zamienia je
app/endpoints/errors.py. Komunikat trafia do klienta jako `detail`, więc musi to być stały, bezpieczny tekst."""


class AppError(Exception):
    def __init__(self, detail: str) -> None:
        super().__init__(detail)
        self.detail = detail


class BadRequestError(AppError):
    """Operacja niedozwolona w tej sytuacji (np. odebranie roli samemu sobie)."""


class NotAuthenticatedError(AppError):
    """Brak sesji, sesja wygasła albo złe dane logowania."""


class ForbiddenError(AppError):
    """Zalogowany użytkownik nie ma uprawnień albo moduł jest wyłączony."""


class NotFoundError(AppError):
    """Rekord nie istnieje albo należy do innego konta (celowo nierozróżniane)."""


class ConflictError(AppError):
    """Stan danych nie pozwala na operację (zajęty termin, przekroczony limit)."""


class InvalidInputError(AppError):
    """Dane mają poprawny format, ale nie spełniają reguł aplikacji."""


class ServiceUnavailableError(AppError):
    """Integracja nie jest skonfigurowana."""


class ExternalServiceError(AppError):
    """Zewnętrzna usługa odrzuciła zapytanie albo nie odpowiada."""
