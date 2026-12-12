# Train.me — wskazówki dla Claude Code

## Konwencje

- **Adresy URL / ścieżki routingu zawsze po angielsku, bez polskich znaków ani słów.** UI, treści i komunikaty w bazie mogą być po polsku, ale segmenty ścieżek (np. `/assistants`, nie `/asystenci`) muszą być angielskimi, ASCII-safe slugami.

## Bezpieczeństwo — zasady obowiązkowe

Każda zmiana w kodzie musi je zachować. Jeśli zadanie wymaga złamania którejś z nich, zatrzymaj się i zapytaj użytkownika.

**Origin i CSRF** (`backend/app/request_guard.py`, podpięty w `main.py` pod `CORSMiddleware`)

- API przyjmuje żądania tylko z originów z `FRONTEND_ORIGIN` (`settings.allowed_origins`). Obcy `Origin` → 403 dla każdej metody; POST/PUT/PATCH/DELETE bez `Origin` → 403. Nie dodawaj `*`, wyrażeń regularnych ani wyjątków od tej reguły w CORS.
- Każde żądanie zmieniające stan, wysłane z ciasteczkiem sesji, musi mieć nagłówek `X-CSRF-Token` (`security.csrf_token_for`). Wyjątki to wyłącznie `CSRF_EXEMPT_PATHS` (login, rejestracja) — nie dopisuj tam nowych ścieżek.
- Endpoint zmieniający stan nigdy nie jest metodą GET. GET nie może niczego zapisywać ani usuwać.
- Frontend woła API zwykłym `fetch(`${API_BASE}/api/...`, { credentials: "include" })` — token dokleja wrapper z `frontend/src/lib/api.js`. Nie obchodź go (XHR, `sendBeacon`, formularz HTML, własna kopia `fetch`) i nie zapisuj tokena w `localStorage`/ciasteczku.
- Żądanie spoza przeglądarki (webhook, worker) nie przejdzie strażnika. Jeśli takie jest potrzebne, uzgodnij z użytkownikiem osobny mechanizm uwierzytelnienia zamiast luzować sprawdzanie.

**SQL**

- Zapytania wyłącznie przez SQLAlchemy (`select()`, `update()`, `delete()`, ORM). W migracjach Alembic surowy SQL tylko jako `sa.text("... :nazwa")` z parametrami.
- Nigdy nie wklejaj wartości do SQL przez f-string, `%`, `.format()` ani konkatenację — dotyczy też `ORDER BY`, nazw kolumn i wzorców `LIKE` (wartość od użytkownika idzie jako parametr, nazwa kolumny z zamkniętej listy w kodzie).

**Walidacja wejścia (Pydantic)** (`backend/app/schemas.py`)

- Każde body żądania to schemat dziedziczący po `InputModel` (`extra="forbid"`). Nie przyjmuj `dict`, `Any`, `Body(...)` bez schematu ani `await request.json()`.
- Każde pole ma ograniczenia: `str` → `max_length` (i `min_length`, gdy wymagane), liczby → `ge`/`le`, listy → `max_length`, zamknięte zbiory wartości → `Literal`/`Role`, e-mail → `EmailStr`, telefon → `PhoneNumber`.
- Identyfikatory: `PathId` w ścieżce, `DbId` w body, `Query(..., ge=1, le=MAX_DB_ID)` w query. Parametry query też mają limity (`Query(max_length=...)`, `ge`/`le`).
- Walidacja formatu nie zastępuje autoryzacji: rekord pobieraj przez `get_owned_*` / `_get_owned_*` z `core/` (lub odpowiednik filtrujący po użytkowniku), a endpoint zabezpieczaj `get_current_user` / `require_roles`.
- Schematy odpowiedzi (`*Out`) nie mogą zawierać haseł, skrótów, tokenów ani kluczy API. `detail` błędu to stały, bezpieczny tekst — nie `str(exception)` z bibliotek ani treść odpowiedzi zewnętrznych usług.

**Frontend: nic do konsoli**

- Zero `console.*` i `debugger` w `frontend/src`. Błąd pokazujesz użytkownikowi w interfejsie (stan typu `error`/`formError`), komunikatem po polsku bez szczegółów technicznych.
- Każde `await fetch(...)` i każda obietnica ma obsługę błędu (`try/catch` lub `.catch`) — bez nieobsłużonych odrzuceń.
- `frontend/src/lib/quietConsole.js` wycisza konsolę w buildzie produkcyjnym; nie usuwaj go ani nie omijaj. To siatka bezpieczeństwa, nie pozwolenie na logowanie.

**Sprawdzenie po zmianie w backendzie:** obcy `Origin` → 403, POST bez `X-CSRF-Token` przy aktywnej sesji → 403, nieznane pole w body → 422.

## Struktura projektu

- `backend/` — FastAPI + SQLAlchemy + Alembic (SQLite), zależności przez `uv` (`uv sync`, `uv run ...`, `uv add <pakiet>`)
  - `backend/app/endpoints/` — **wyłącznie HTTP**: routing, parametry, kody odpowiedzi, ciasteczka. Bez zapytań do bazy i reguł biznesowych; endpoint woła funkcję z pliku o tej samej nazwie w `core/`. Zależności (`get_current_*`, `require_roles`, `require_module`) są w `deps.py`.
  - `backend/app/core/` — **cała logika**, bez importów z `fastapi` i `app.endpoints`. Zamiast `HTTPException` zgłaszaj błędy z `core/errors.py`; na kody HTTP zamienia je `endpoints/errors.py`.
- `frontend/` — Svelte 5 + Vite, prosty router oparty o History API (`pathByView`/`viewByPath` w `App.svelte`) — bez zewnętrznej biblioteki routingu
- Środowisko pokazowe (`backend/app/core/demo.py`, `frontend/src/lib/demo/`) jest izolowane: tylko tabele `demo_*`, tylko `/api/demo/*`, sesje w `demo_sessions` (`get_current_demo_account`). Nie łącz go z tabelami ani endpointami systemu.

## Uruchamianie

```
cd backend && uv run alembic upgrade head && uv run uvicorn app.main:app --reload --port 8000
cd frontend && npm run dev
```

Szczegóły w `README.md`.
