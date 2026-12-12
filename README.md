# Train.me

Backend: FastAPI + SQLAlchemy + Alembic (SQLite).
Frontend: Svelte 5 + Vite. Strona pobiera tekst powitania z API i wyświetla go, zachowując styl (kolory, font Inter, logo) ze strony referencyjnej.

## Backend

Zarządzanie paczkami przez [uv](https://docs.astral.sh/uv/).

```
cd backend
uv sync                       # instaluje zależności do .venv
uv run alembic upgrade head   # tworzy app.db i tabelę greetings
uv run uvicorn app.main:app --reload --port 8000
```

Dodawanie nowej paczki: `uv add <nazwa>`.

### Struktura kodu (`backend/app`)

- `endpoints/` - wyłącznie warstwa HTTP: adresy, parametry, kody odpowiedzi, ciasteczka. Każdy plik woła plik o tej samej nazwie w `core/`. Wspólne: `deps.py` (zalogowany użytkownik, role, `require_module`) i `errors.py` (zamiana błędów logiki na kody HTTP).
- `core/` - cała logika i zapytania do bazy, bez FastAPI. Błędy zgłasza klasami z `core/errors.py` (np. `NotFoundError` → 404, `ConflictError` → 409). Logika rozmów głosowych jest w `core/voice/`.
- `voice/agent.py` - osobny proces: worker głosowy, korzysta z `core/`.
- Wspólne dla obu warstw: `models.py`, `schemas.py`, `database.py`, `config.py`. Start aplikacji: `main.py`, ochrona żądań: `request_guard.py`, polecenia terminala: `cli.py`.

### Autentykacja

Sesyjna, oparta o ciasteczko `httpOnly` + tabelę `sessions` w bazie (nie JWT) - dzięki temu sesję da się natychmiast unieważnić (np. wylogowanie, blokada konta) samym usunięciem wiersza. W bazie trzymany jest tylko SHA-256 skrótu tokena, nie sam token.

- `POST /api/auth/register` - `{email, password}`
- `POST /api/auth/login` - `{email, password}`, ustawia ciasteczko `session_id`
- `POST /api/auth/logout` - kasuje sesję w bazie i ciasteczko
- `GET /api/auth/me` - dane zalogowanego użytkownika (401 jeśli brak/wygasła sesja)

Sesja ma sliding expiration (domyślnie 7 dni, `SESSION_TTL_MINUTES`) - każde użycie ją przedłuża.

Konfiguracja produkcyjna: skopiuj `backend/.env.example` do `backend/.env` i ustaw `ENVIRONMENT=production`, `FRONTEND_ORIGIN` na realny origin frontendu oraz uruchom całość po HTTPS (`SESSION_COOKIE_SECURE=true` wymaga HTTPS, inaczej przeglądarka odrzuci ciasteczko). Domyślnie w `ENVIRONMENT=development` ciasteczko jest bez flagi `Secure`, żeby działało po zwykłym HTTP lokalnie.

### Ochrona żądań (Origin + CSRF)

`app/request_guard.py` sprawdza każde żądanie, zanim trafi do endpointu:

- `Origin` musi być na liście z `FRONTEND_ORIGIN` (kilka adresów po przecinku, np. produkcyjny i `http://localhost:5173`). Obcy origin → 403; żądanie zmieniające stan bez nagłówka `Origin` → 403.
- POST/PUT/PATCH/DELETE z ciasteczkiem sesji wymaga nagłówka `X-CSRF-Token`. Token jest wyprowadzany z tokena sesji (HMAC), backend odsyła go w nagłówku odpowiedzi dla zalogowanego użytkownika, a frontend dokleja automatycznie (`frontend/src/lib/api.js`). Logowanie i rejestrację chroni samo sprawdzenie Origin.

Lokalnie otwieraj frontend pod adresem wpisanym w `FRONTEND_ORIGIN` - `http://127.0.0.1:5173` albo inny port to dla backendu inny origin.

### Role

Każde konto ma jedną rolę (`users.role`); backend sprawdza ją przy każdym żądaniu (403 przy braku uprawnień), a frontend pokazuje odpowiednią stronę główną.

- `client` - domyślna przy rejestracji: asystenci, lokalizacje, rezerwacje, kalendarz (własne dane).
- `administrator` - wszystko co klient + panel administratora (`/admin`, `/api/admin/*`) i widok sprzątania własnych obiektów.
- `room_cleaner` - tylko widok sprzątania (`/cleaning`, `/cleaning/history`, `/cleaning/calendar`, `/api/cleaning/*`) dla obiektów konta, do którego przypisał go administrator (`users.employer_id`). Nie widzi danych gości. Domyślnie sprząta wszystkie budynki tego konta; pracodawca (klient lub administrator) może to zawęzić do wybranych na stronie `/cleaners` (`/api/cleaners`, tabela `cleaner_locations`).
- `doctor` - lekarz gabinetu (tylko konta skonfigurowane jako gabinety): podgląd danych właściciela (`users.employer_id`) bez prawa zmian. Lekarz to ta sama osoba co specjalista w lokalizacjach (`specialists`): strona `/doctors` pokazuje jego lokalizacje, godziny pracy i konto do logowania (`specialists.account_id`, najwyżej jedno). Konta zakłada, usuwa i zmienia im hasła właściciel (`/api/doctors`); rolę może też nadać administrator, a właściciel łączy potem takie konto z lekarzem na `/doctors`. Kolumna `account_id` nie ma klucza obcego, więc kod usuwający konto lub zmieniający mu rolę musi wywołać `unlink_account`. Lekarz widzi lokalizacje, rezerwacje, kalendarz, rozmowy, raporty i karty **wszystkich** pacjentów gabinetu. Odczyty idą przez `get_current_viewer` (zwraca konto właściciela), więc tej zależności wolno używać tylko w endpointach GET; zapisy wymagają `get_current_manager` i dla lekarza kończą się 403. W interfejsie elementy do edycji owija `OwnerOnly.svelte` (nakładka z informacją, że zmieniać może tylko właściciel) - nowy przycisk edycji na stronie dostępnej dla lekarza też trzeba nim owinąć.

Pierwszego administratora ustawia się w `backend/.env`: `ADMIN_EMAILS=adres@domena.pl` (kilka adresów po przecinku) i restart serwera. Kolejne konta i role nadaje już administrator w panelu.

Pokój wymaga sprzątania, gdy od ostatniego wpisu w `room_cleanings` ktoś się z niego wymeldował.
Klient może ręcznie oznaczyć pokój jako posprzątany lub do posprzątania (edycja pokoju na `/locations`, `PUT /api/resources/{id}/cleaning`).
Pokój wymagający sprzątania nie przyjmie pobytu obejmującego dzisiejszy dzień (rezerwacje na przyszłe daty są dozwolone) - dotyczy asystenta głosowego i rezerwacji ręcznych (`app/core/room_state.py`).

### Konfigurator systemu (moduły i typy lokali)

Klient sam składa swój system na stronie `/configurator` (`GET/PUT /api/workspace`) z modułów zdefiniowanych w `app/core/modules.py`: wirtualny asystent (zawsze włączony, 1 asystent = 500 minut), baza wiedzy, lokale, kalendarz i rezerwacje, serwis sprzątający. Wybór trafia do tabeli `account_modules`; wyłączony moduł zwraca 403 (`require_module`) i znika z menu, ale jego dane zostają.

- **Typ lokali** (`app/core/venue_types.py`) - jeden na konto: noclegi (rezerwacja na noce), restauracje, punkty usługowe i gabinety (rezerwacja na godziny). Każdy lokal ma kolumnę `venue_type`; po zmianie typu konto widzi tylko lokale nowego typu, a pozostałe są ukryte (nie usunięte).
- **Model danych**: `locations` → `resources` (pokój / stolik / stanowisko / specjalista) → `bookings` (`start_at`-`end_at`; pobyt hotelowy to przyjazd 15:00 - wyjazd 11:00). Usługi z czasem trwania i ceną: `offerings` (+ `offering_resources` - kto je wykonuje), edytowane w szczegółach lokalu. Zasobu z rezerwacjami (także minionymi) nie da się usunąć - zostaje nieaktywny (`is_active`), a rezerwacje i karty pacjentów są przy nim nadal.
- **Rezerwacje**: `POST/PATCH /api/bookings` przyjmuje `kind: "night"` (`check_in`, `check_out`) albo `kind: "slot"` (`start_at`, `party_size` lub `offering_id`) - zgodnie z typem lokali konta. `GET /api/free-slots` podpowiada wolne godziny (`app/core/slots.py`: starty co 15 min w godzinach otwarcia, najmniejszy pasujący zasób).
- **Główne informacje** (`/business`, `/api/business-profile`) i **szczegóły lokalu** (`/api/locations/{id}/details`): kontakt, godziny otwarcia, dni zamknięte, informacje dla asystenta. Oba dokumenty trafiają do wiedzy asystenta przed każdą rozmową.
- **Gabinety**: nagrywanie rozmów domyślnie wyłączone (ustawienie w module asystenta), domyślny wstęp nie zapowiada nagrania, a asystent dostaje zasady medyczne (bez dopytywania o objawy, 112 w nagłych przypadkach).

- **Specjaliści** (`app/core/specialists.py`, `GET/POST /api/specialists`, `PUT /api/specialists/{id}`): jedna osoba może przyjmować w kilku lokalizacjach. Każde przypisanie to osobny zasób (`resources`) z godzinami pracy (`working_hours`), a zasoby tej samej osoby łączy `specialist_id`. Godziny pracy w różnych lokalizacjach nie mogą się nakładać, a wizyty osoby blokują się nawzajem niezależnie od lokalizacji (`Booking.overlapping`).
- **Powitanie asystenta**: tekst ustawia właściciel w jednym miejscu (początek rozmowy), a odtwarza go system, nie model. Model ma zakaz ponownego witania się (`_greeting_rules` w `app/core/voice/prompt.py`), a powitanie z początku jego odpowiedzi wycina `app/core/voice/greeting.py` - tak samo w rozmowie telefonicznej i testowej. Zmieniony początek rozmowy sprawdza przed zapisem Gemini (`app/core/voice/intro_check.py`): musi informować, że rozmówca rozmawia z wirtualnym asystentem, a przy włączonym nagrywaniu także o nagrywaniu. Bez tych informacji zapis kończy się 422, a bez `GOOGLE_API_KEY` lub przy awarii Gemini - 503 (tekst domyślny zapisuje się zawsze). Tak samo sprawdzany jest zapisany własny tekst przy włączaniu nagrywania w konfiguratorze (`PUT /api/workspace`).
- **Karta pacjenta** (moduł `patient_cards`, `app/core/patient_cards.py`): tylko gabinety, domyślnie wyłączona, wymaga kalendarza i rezerwacji. Dotyczy wizyt umówionych przez asystenta w rozmowie - przycisk jest w raporcie (`/reports`), dokument na `/reports/patient-card?booking=ID`. Termin, usługa i specjalista pochodzą zawsze z rezerwacji; dane pacjenta startują z rezerwacji, a po edycji zapisują się w `patient_cards` (`GET/PUT /api/patient-cards/{booking_id}`, PDF: `/pdf`). Szablon PDF to `app/core/patient_card_pdf.py`, podgląd - `frontend/src/lib/PatientCardPage.svelte`.

### Administrator systemu

Rola `system_admin` - ponad zwykłym administratorem. Po zalogowaniu widzi wyłącznie własny panel (`/system`, `app/core/system_admin.py`): przegląd wszystkich kont (branża, konfiguracja, asystenci, rozmowy, wykorzystane minuty z puli) oraz zarządzanie kontami pokazowymi z ich podglądem. Nie ma dostępu do widoków klienta, a zwykły administrator nie widzi go w swoim panelu i nie może nadać tej roli.

Stałe konto `app.admin@trainme.pl` (`SYSTEM_ADMIN_EMAIL` w `app/core/roles.py`) zakłada sam serwer przy starcie, z hasłem ze zmiennej `SYSTEM_ADMIN_PASSWORD` (minimum 12 znaków). Zmiana tej zmiennej podmienia hasło przy następnym starcie i wylogowuje konto. Tego adresu nie da się zarejestrować ani użyć w panelu administratora czy dla konta pokazowego, nawet gdy zmienna jest pusta.

Kolejne konta zakłada się z terminala (hasło podajesz interaktywnie, minimum 12 znaków; istniejące konto można awansować):

```
cd backend
uv run python -m app.cli create-system-admin --email admin@twojadomena.pl
```

### Środowisko pokazowe (konta demo)

Izolowane środowisko dla potencjalnych klientów: jeden wirtualny asystent (konfiguracja i test rozmowy w przeglądarce, bez telefonu), jeden lokal (rezerwowany w całości) i kalendarz rezerwacji.

- **Osobne dane**: tabele `demo_accounts`, `demo_sessions`, `demo_assistants`, `demo_locations`, `demo_bookings`, `demo_calls` - bez powiązań z danymi systemu. W wersji pokazowej nie ma pokoi: rezerwuje się cały lokal (liczba gości i cena za noc są przy lokalu), w danym terminie najwyżej jedna rezerwacja. API: `/api/demo/*` (`app/core/demo.py`), strony: `/demo`, `/demo/location`, `/demo/calendar` (`frontend/src/lib/demo/`).
- **Konta** zakłada tylko administrator systemu (panel `/system/demo`, `POST /api/system/demo-accounts`; podgląd konta: `GET /api/system/demo-accounts/{id}`). Hasło generuje przeglądarka administratora - backend zapisuje wyłącznie skrót i nigdy go nie zwraca; dane logowania administrator przekazuje sam.
- **Logowanie** tym samym formularzem (`/api/auth/login`): gdy e-maila nie ma wśród użytkowników, sprawdzane są konta pokazowe. Sesja demo trafia do `demo_sessions` - zwykłe API zwraca dla niej 401, a API demo nie przyjmuje zwykłych sesji.
- **Test rozmowy** na stronie `/demo` (`app/core/demo_voice.py`, `/api/demo/test/*`) działa jak test w systemie: mowa rozpoznawana w przeglądarce, odpowiedzi Gemini, głos Fish Audio. Asystent zna tylko dane demo i przyjmuje prawdziwe rezerwacje całego lokalu do kalendarza demo (od razu potwierdzone, oznaczone jako „asystent”). Dostępność sprawdza na żywo przy każdym pytaniu i ponownie przy zapisie (jedno polecenie SQL); gdy w terminie nie ma miejsc, proponuje do 3 najbliższych wolnych terminów o tej samej długości pobytu (przesunięcie do 7 dni); za dużej grupy nie przyjmie w żadnym terminie. Głos „Wojciech” to identyfikator modelu z `DEMO_VOICE_ID` w `backend/.env` (puste = głos domyślny). Limit: 50 rozmów na konto.
- **Powitanie** w demo działa jak w systemie: jeden tekst (`demo_assistants.greeting`), sprawdzany przez Gemini przy zmianie (bez wymogu nagrywania, bo demo nie nagrywa) i nie do przerwania; pytanie „W czym mogę pomóc?” dochodzi samo.
- **Historia rozmów** (`/demo/calls`, `/api/demo/calls`, `/api/demo/calls/stats`): każda rozmowa testowa zapisuje się w `demo_calls` przy każdej wymianie zdań - z wynikiem (rezerwacja / przekierowanie / informacja) i czasem trwania.
- **Czas życia: 7 dni.** Wygasłe konto nie może się zalogować i jest usuwane razem z danymi (przy starcie API i przy otwarciu listy kont w panelu).

### Podsumowania rozmów

Strona `/calls_summary` (`/api/calls`) pokazuje rozmowy asystentów: transkrypcję, nagranie i rezerwacje z rozmowy.

- Asystent nie podsumowuje ustaleń w trakcie rozmowy. Od razu potwierdza tylko imię i nazwisko (wypowiada je w zdaniu, bez literowania), a o zgodę na rezerwację pyta raz, na końcu (`confirmation_rules` w `app/core/voice/prompt.py`, wspólne z demo). Rezerwacji z nazwiskiem, którego rozmówca nie usłyszał, kod nie przyjmie (`name_was_confirmed`).
- Asystent mówi krótko (`CONVERSATION_STYLE` w `app/core/voice/prompt.py`), a rozmówca może mu przerwać w każdej chwili poza wstępem (informacja o asystencie i nagrywaniu, `_say_opening`). W telefonie steruje tym `TURN_HANDLING` w `app/voice/agent.py` (wykrywanie lokalne, bez wysyłania dźwięku do LiveKit), w teście i w demo - `frontend/src/lib/bargeIn.js`, które odróżnia rozmówcę od echa asystenta. W historii zostaje tylko część wypowiedzi, którą rozmówca usłyszał.
- Rezerwacja przyjęta przez asystenta ma `bookings.status = "pending"` i `call_id` rozmowy. Termin jest zablokowany od razu, ale właściciel musi ją potwierdzić (`POST /api/bookings/{id}/confirm`, z możliwością poprawienia danych) albo odrzucić (`DELETE /api/bookings/{id}`).
- Nagrania zapisuje worker głosowy lokalnie do `backend/recordings/call_<id>.ogg` (katalog z `RECORDINGS_DIR`), bez wysyłania do chmury LiveKit. API i worker muszą widzieć ten sam dysk.

### Raporty

Strona `/reports` (`/api/reports`, `app/core/call_reports.py`) jest dostępna w każdej konfiguracji systemu. Pokazuje zakończoną rozmowę jako czat, a w panelu po prawej podstawowe dane i krótkie podsumowanie od Gemini (`GOOGLE_API_KEY`, `GEMINI_MODEL`).

- Podsumowanie powstaje samo: po rozmowie worker głosowy dopisuje zlecenie do tabeli `call_reports`, a proces API przygotowuje je w tle (kolejka jest w bazie, więc przetrwa restart). API musi więc działać i mieć `GOOGLE_API_KEY`.
- `POST /api/reports/{call_id}/summary` zleca podsumowanie ponownie. Tak samo uzupełnia się rozmowy sprzed wprowadzenia raportów - nie są podsumowywane automatycznie.

### Początek rozmowy i statystyki asystentów

- **Początek rozmowy** (`/api/call-settings`, zakładka na `/assistants`): wspólny tekst, od którego zaczyna każdy asystent konta - domyślnie informuje, że to wirtualny asystent i że rozmowa jest nagrywana. To jedyne powitanie w panelu; jeśli nie kończy się pytaniem, system dodaje „W czym mogę pomóc?” (`follow_up_for`). Dawne `assistants.greeting` jest dołączane do tego tekstu i znika przy pierwszym zapisie. Tu też ustawia się numer przekierowania do człowieka (`users.handoff_number`).
- **Kontekst** (`/api/assistant-context`, zakładka na `/assistants`): kartka z wiedzą wspólną dla wszystkich asystentów konta - sekcje z tekstem, sekcje z polami nazwa-wartość oraz sekcja z obiektami i pokojami z bazy. Dokument (JSON w `users.assistant_context`, schemat `ContextDocument`) trafia do promptu w `app/core/voice/prompt.py`; puste pola i sekcje są pomijane. Edycja obiektów i pokoi na kartce zapisuje się zwykłymi endpointami `/api/locations` i `/api/resources`.
- **Wynik rozmowy** (`calls.outcome`): `booked` (przyjęta rezerwacja), `handoff` (asystent użył `request_human`), `info` (pytania bez rezerwacji), `failed` + `failure_reason`. Ustala go worker głosowy po rozmowie (`booking.decide_outcome`); rozmowy odrzucone (asystent wyłączony, limit minut) są zapisywane od razu jako nieudane.
- **Statystyki** (`GET /api/calls/stats?days=&tz_offset=`): wyniki, godziny szczytu, najczęstsze tematy pytań i powody niepowodzeń. Tematy rozpoznawane są słowami kluczowymi w wypowiedziach rozmówcy (`app/core/call_stats.py`, lista `TOPICS`).

### Asystent głosowy

Rozmowy telefoniczne prowadzi osobny proces (worker) oparty o [LiveKit Agents](https://docs.livekit.io/agents/):

```
Gość ──tel.──> operator SIP ──> LiveKit ──> worker (app/voice/agent.py)
                                              ├─ mowa → tekst:  Soniox
                                              ├─ LLM:           Google Gemini Flash-Lite
                                              ├─ tekst → mowa:  Fish Audio
                                              └─ narzędzia:     dostępność i rezerwacje (app/core/voice/booking.py):
                                                                noclegi - check_availability / create_reservation,
                                                                pozostałe typy - find_free_times / create_booking
```

```
cd backend
uv run python -m app.voice.agent dev
```

Worker wymaga kluczy `LIVEKIT_*`, `GOOGLE_API_KEY`, `FISH_AUDIO_API_KEY` i `SONIOX_API_KEY` w `backend/.env` (opis w `.env.example`) - bez nich kończy się komunikatem z listą braków. Samo API i panel działają bez tych kluczy.

Asystenta rozpoznajemy po numerze, na który zadzwonił gość (`assistants.phone_number`). Po zmianie numeru w panelu backend aktualizuje w LiveKit trunk przychodzący `trainme-inbound` i regułę, która kieruje każde połączenie do workera. Numer trzeba wcześniej kupić u operatora SIP (np. Twilio) i skierować jego trunk na adres SIP projektu LiveKit.

Asystent jest jeden na konto i odbiera wiele rozmów naraz. Liczba asystentów wybrana w konfiguratorze wyznacza tylko pulę minut (1 asystent = 500 min). Głos to zawsze „Wojciech” - identyfikator modelu z `DEMO_VOICE_ID` w `backend/.env` (puste = `FISH_AUDIO_DEFAULT_VOICE_ID` albo głos domyślny), ten sam w systemie i w wersji pokazowej.

- `GET /api/assistant`, `PATCH /api/assistant` - asystent konta (włączony/wyłączony, numer, cechy)
- `POST /api/assistant/test-call`, `/api/assistant/test/*` - rozmowa próbna i test bez telefonu
- `GET /api/integrations` - które integracje mają ustawione klucze
- `GET /api/calls` - historia rozmów z transkryptami
- `GET /api/calls/live` - trwające rozmowy z bieżącą transkrypcją (worker zapisuje ją po każdej wypowiedzi); strona `/assistants` odpytuje go co 4 s

## Frontend

```
cd frontend
npm install
npm run dev
```

Frontend działa na http://localhost:5173 i proxuje żądania `/api/*` do backendu na porcie 8000.
