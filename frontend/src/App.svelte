<script>
  import { API_BASE, watchSessionExpiry } from "./lib/api.js";
  import { fly } from "svelte/transition";
  import { capitalizeName } from "./lib/format.js";
  import AuthCard from "./lib/AuthCard.svelte";
  import AssistantsPage from "./lib/AssistantsPage.svelte";
  import AssistantTestPage from "./lib/AssistantTestPage.svelte";
  import LocationsPage from "./lib/LocationsPage.svelte";
  import CalendarPage from "./lib/CalendarPage.svelte";
  import ReservationsPage from "./lib/ReservationsPage.svelte";
  import AccountPage from "./lib/AccountPage.svelte";
  import AdminPage from "./lib/AdminPage.svelte";
  import CleaningPage from "./lib/CleaningPage.svelte";
  import CleanersPage from "./lib/CleanersPage.svelte";
  import DoctorsPage from "./lib/DoctorsPage.svelte";
  import CallsSummaryPage from "./lib/CallsSummaryPage.svelte";
  import ReportsPage from "./lib/ReportsPage.svelte";
  import PatientCardPage from "./lib/PatientCardPage.svelte";
  import ConfiguratorPage from "./lib/ConfiguratorPage.svelte";
  import BusinessInfoPage from "./lib/BusinessInfoPage.svelte";
  import DayCalendarPage from "./lib/DayCalendarPage.svelte";
  import DemoApp from "./lib/demo/DemoApp.svelte";
  import SystemAdminApp from "./lib/system/SystemAdminApp.svelte";
  import { DEFAULT_VENUE } from "./lib/venue.js";
  import { provideAccess } from "./lib/access.js";
  import { canLeave } from "./lib/leaveGuard.js";

  let user = $state(null);
  let checkingSession = $state(true);

  const pathByView = {
    dashboard: "/",
    assistants: "/assistants",
    assistantTest: "/assistants/test",
    locations: "/locations",
    calendar: "/calendar",
    reservations: "/reservations",
    account: "/account",
    cleaners: "/cleaners",
    doctors: "/doctors",
    callsSummary: "/calls_summary",
    reports: "/reports",
    patientCard: "/reports/patient-card",
    admin: "/admin",
    cleaning: "/cleaning",
    cleaningHistory: "/cleaning/history",
    cleaningCalendar: "/cleaning/calendar",
    configurator: "/configurator",
    businessInfo: "/business",
  };
  const viewByPath = {
    "/": "dashboard",
    "/assistants": "assistants",
    "/assistants/test": "assistantTest",
    "/locations": "locations",
    "/calendar": "calendar",
    "/reservations": "reservations",
    "/account": "account",
    "/cleaners": "cleaners",
    "/doctors": "doctors",
    "/calls_summary": "callsSummary",
    "/reports": "reports",
    "/reports/patient-card": "patientCard",
    "/admin": "admin",
    "/cleaning": "cleaning",
    "/cleaning/history": "cleaningHistory",
    "/cleaning/calendar": "cleaningCalendar",
    "/configurator": "configurator",
    "/business": "businessInfo",
  };

  // Widoki dostępne dla każdej roli - backend pilnuje tego samego po swojej stronie (403).
  const managerViews = [
    "assistants", "assistantTest", "locations", "calendar", "reservations", "cleaners", "doctors", "callsSummary", "reports", "patientCard", "configurator", "businessInfo",
  ];
  const cleaningViews = ["cleaning", "cleaningHistory", "cleaningCalendar"];
  // Lekarz: tylko podgląd, więc bez stron służących wyłącznie do edycji.
  const doctorViews = ["locations", "calendar", "reservations", "callsSummary", "reports", "patientCard"];
  const viewsByRole = {
    administrator: ["dashboard", "account", "admin", ...managerViews, ...cleaningViews],
    client: ["dashboard", "account", ...managerViews],
    room_cleaner: ["dashboard", "account", ...cleaningViews],
    doctor: ["dashboard", "account", ...doctorViews],
  };
  const MANAGER_ROLE_KEYS = ["administrator", "client"];
  const roleLabels = {
    administrator: "Administrator",
    client: "Klient",
    room_cleaner: "Serwis sprzątający",
    doctor: "Lekarz",
    system_admin: "Administrator systemu",
  };

  function viewFromPath(pathname) {
    return viewByPath[pathname] ?? "dashboard";
  }

  let view = $state(viewFromPath(window.location.pathname));

  // Rekord wskazany w adresie (?call=12, ?booking=34, ?location=5) - działa też po odświeżeniu i przycisku „wstecz”.
  function idsFromUrl() {
    const params = new URLSearchParams(window.location.search);
    const id = (name) => Number(params.get(name)) || null;
    return { call: id("call"), booking: id("booking"), location: id("location"), adding: params.has("new") };
  }

  let urlIds = $state(idsFromUrl());

  let currentUrl = window.location.pathname + window.location.search;

  function navigate(nextView, query = "") {
    if (nextView !== view && !canLeave()) return;
    view = nextView;
    const url = (pathByView[nextView] ?? "/") + query;
    if (window.location.pathname + window.location.search !== url) {
      window.history.pushState({}, "", url);
    }
    currentUrl = url;
    urlIds = idsFromUrl();
  }

  window.addEventListener("popstate", () => {
    const nextView = viewFromPath(window.location.pathname);
    if (nextView !== view && !canLeave()) {
      // Przeglądarka zdążyła już zmienić adres - przywracamy adres strony, na której zostajemy.
      window.history.pushState({}, "", currentUrl);
      return;
    }
    view = nextView;
    currentUrl = window.location.pathname + window.location.search;
    urlIds = idsFromUrl();
  });

  // Konfiguracja systemu konta (włączone moduły) - z niej wynikają widoki, menu i kafelki.
  let workspace = $state(null);
  let workspaceError = $state("");

  async function loadWorkspace() {
    try {
      const res = await fetch(`${API_BASE}/api/workspace`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      workspace = await res.json();
      workspaceError = "";
    } catch {
      workspace = null;
      workspaceError = "Nie udało się wczytać konfiguracji systemu. Odśwież stronę, aby spróbować ponownie.";
    }
  }

  // Pierwsza wizyta: od zatwierdzenia pierwszej konfiguracji do następnego logowania witamy bez "z powrotem".
  // sessionStorage, żeby odświeżenie strony nie zmieniało powitania.
  const FIRST_VISIT_KEY = "first-visit-user";
  let firstVisit = $state(false);

  function setFirstVisit(userId) {
    firstVisit = userId !== null;
    try {
      if (firstVisit) sessionStorage.setItem(FIRST_VISIT_KEY, String(userId));
      else sessionStorage.removeItem(FIRST_VISIT_KEY);
    } catch {
      // Brak dostępu do sessionStorage - powitanie działa do odświeżenia strony.
    }
  }

  function restoreFirstVisit(userId) {
    try {
      firstVisit = sessionStorage.getItem(FIRST_VISIT_KEY) === String(userId);
    } catch {
      firstVisit = false;
    }
  }

  async function loadSession() {
    try {
      const res = await fetch(`${API_BASE}/api/auth/me`, { credentials: "include" });
      if (res.ok) {
        const sessionUser = await res.json();
        // Administrator systemu nie ma własnego systemu do skonfigurowania.
        if (sessionUser.role !== "system_admin") await loadWorkspace();
        restoreFirstVisit(sessionUser.id);
        user = sessionUser;
      } else if (res.status === 401) {
        // Konta pokazowe mają osobne sesje - zwykłe /api/auth/me ich nie rozpoznaje.
        const demoRes = await fetch(`${API_BASE}/api/demo/me`, { credentials: "include" });
        if (demoRes.ok) user = await demoRes.json();
      }
    } catch {
      // Brak połączenia z serwerem - pokazujemy ekran logowania.
    } finally {
      checkingSession = false;
    }
  }

  // Pokazywane na ekranie logowania po utracie sesji (nie po świadomym wylogowaniu).
  let sessionExpired = $state(false);

  watchSessionExpiry(() => {
    if (!user) return;
    user = null;
    roomsToClean = null;
    menuOpen = false;
    sessionExpired = true;
    workspace = null;
  });

  async function handleLogout() {
    if (!canLeave()) return;
    try {
      await fetch(`${API_BASE}/api/auth/logout`, { method: "POST", credentials: "include" });
    } catch {
      // Serwer niedostępny - i tak czyścimy stan po stronie przeglądarki.
    }
    user = null;
    workspace = null;
    roomsToClean = null;
  }

  loadSession();

  // Motyw startowy ustawia skrypt w index.html (zapisany wybór albo ustawienie systemu).
  let theme = $state(document.documentElement.dataset.theme === "dark" ? "dark" : "light");

  function toggleTheme() {
    theme = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = theme;
    try {
      localStorage.setItem("theme", theme);
    } catch {
      // Brak dostępu do localStorage (np. tryb prywatny) - motyw działa do odświeżenia strony.
    }
  }

  let menuOpen = $state(false);

  function toggleMenu() {
    menuOpen = !menuOpen;
  }

  function closeMenu() {
    menuOpen = false;
  }

  let authCardKey = $state(0);

  // Przejście po zalogowaniu: kurtyna zasłania ekran logowania ("cover"), pod nią podmieniamy
  // widok na zalogowany i odsłaniamy go ("reveal"), a elementy strony wjeżdżają (entering).
  let loginTransition = $state(null); // null | "cover" | "reveal"
  let entering = $state(false);

  const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // Konfigurator nie jest częścią systemu - to osobny ekran. Po zalogowaniu pokazujemy go tylko kontu, które
  // jeszcze nie zatwierdziło konfiguracji; skonfigurowane konto trafia od razu do systemu, a do konfiguratora
  // wraca z menu konta.
  async function handleLoggedIn(loggedInUser) {
    sessionExpired = false;
    setFirstVisit(null);
    // Konto pokazowe nie ma konfiguracji systemu - od razu przechodzi do swojego środowiska (/demo).
    const prepare = ["demo", "system_admin"].includes(loggedInUser.role) ? async () => {} : loadWorkspace;

    if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
      await prepare();
      navigate("dashboard");
      user = loggedInUser;
      return;
    }

    loginTransition = "cover";
    // Konfigurację systemu pobieramy, gdy kurtyna zasłania ekran - widok pojawia się od razu kompletny.
    await Promise.all([wait(1150), prepare()]);
    navigate("dashboard");
    user = loggedInUser;
    entering = true;
    loginTransition = "reveal";
    await wait(1000);
    loginTransition = null;
    await wait(1400);
    entering = false;
  }

  function goHome() {
    closeMenu();
    navigate("dashboard");
    // Wymusza remount AuthCard, resetując go z powrotem do widoku logowania.
    authCardKey++;
  }

  let role = $derived(user?.role ?? "client");
  // Środowisko pokazowe: osobne strony i osobne API - nic z systemu nie jest renderowane.
  let isDemo = $derived(role === "demo");
  // Administrator systemu: własny panel (/system), bez widoków klienta.
  let isSystemAdmin = $derived(role === "system_admin");
  // Nieskonfigurowane konto nie może korzystać z systemu - kreator pokazuje się na każdej stronie, dopóki
  // właściciel go nie zatwierdzi (także po odświeżeniu). Skonfigurowane - tylko na wyraźne żądanie z menu konta.
  let needsConfiguration = $derived(workspace?.settings ? !workspace.settings.configured : false);
  let inConfigurator = $derived(
    !!user && MANAGER_ROLE_KEYS.includes(role) && (view === "configurator" || needsConfiguration),
  );

  function enterSystem(savedWorkspace) {
    // Przed podmianą workspace: konto dopiero teraz kończy pierwszą konfigurację.
    if (needsConfiguration) setFirstVisit(user.id);
    workspace = savedWorkspace;
    navigate("dashboard");
  }
  let isCleaner = $derived(role === "room_cleaner");
  let isAdmin = $derived(role === "administrator");
  let isDoctor = $derived(role === "doctor");
  // Elementy do edycji są dla lekarza zasłonięte (OwnerOnly.svelte).
  provideAccess(() => isDoctor);
  // Moduł, który musi być włączony w konfiguratorze, żeby widok był dostępny (backend zwraca wtedy 403).
  const moduleByView = {
    assistants: "assistant",
    assistantTest: "assistant",
    callsSummary: "assistant",
    locations: "venues",
    doctors: "venues",
    calendar: "reservations",
    reservations: "reservations",
    patientCard: "patient_cards",
    cleaners: "cleaning",
    cleaning: "cleaning",
    cleaningHistory: "cleaning",
    cleaningCalendar: "cleaning",
  };
  let enabledModules = $derived(new Set((workspace?.modules ?? []).filter((m) => m.enabled).map((m) => m.key)));
  // Bez przypisanego gabinetu (albo gdy właściciel zmienił branżę) backend nie zwraca lekarzowi żadnego modułu.
  let doctorUnassigned = $derived(isDoctor && !!workspace && enabledModules.size === 0);
  // Typ lokali konta (noclegi / restauracja / punkt usługowy / gabinet) - słownictwo i formularze stron.
  let venue = $derived(workspace?.venue ?? DEFAULT_VENUE);

  function viewAllowed(candidate) {
    if (!(viewsByRole[role] ?? viewsByRole.client).includes(candidate)) return false;
    // Konta lekarzy istnieją tylko w gabinetach.
    if (candidate === "doctors" && venue.type !== "clinic") return false;
    if (doctorUnassigned && doctorViews.includes(candidate)) return false;
    const module = moduleByView[candidate];
    return !module || enabledModules.has(module);
  }

  // Adres spoza uprawnień roli albo wyłączonego modułu (np. sprzątający na /locations) pokazuje stronę główną.
  let activeView = $derived(viewAllowed(view) ? view : "dashboard");
  let calendarView = $derived(isCleaner ? "cleaningCalendar" : "calendar");
  let showCalendar = $derived(viewAllowed(calendarView));

  // Liczba pokoi czekających na sprzątanie - plakietka na kafelku strony głównej.
  let roomsToClean = $state(null);

  $effect(() => {
    if (!user || activeView !== "dashboard" || !(isCleaner || isAdmin) || !enabledModules.has("cleaning")) return;
    fetch(`${API_BASE}/api/cleaning/rooms`, { credentials: "include" })
      .then((res) => (res.ok ? res.json() : []))
      .then((rooms) => (roomsToClean = rooms.filter((room) => room.needs_cleaning).length))
      .catch(() => (roomsToClean = null));
  });

  const managerFeatures = [
    {
      title: "Główne informacje",
      description: "Nazwa, kontakt, godziny otwarcia i zasady wspólne dla wszystkich lokali - asystent zna je w każdej rozmowie.",
      action: () => navigate("businessInfo"),
      view: "businessInfo",
      navLabel: "Informacje",
    },
    {
      title: "Wirtualny asystent",
      description: "Numer, powitanie i zasady rozmowy, podgląd rozmów na żywo i statystyki asystenta.",
      action: () => navigate("assistants"),
      view: "assistants",
      navLabel: "Wirtualny asystent",
    },
    {
      title: "Lokalizacje",
      get description() {
        if (venue.use_rooms === false) return "Lokale na mapie i ich szczegóły - pojemność i cena całego lokalu.";
        return `Lokale na mapie, ich szczegóły oraz ${venue.resource_plural}.`;
      },
      action: () => navigate("locations"),
      view: "locations",
      navLabel: "Lokalizacje",
    },
    {
      title: "Rezerwacje",
      description: "Przeglądaj i obsługuj rezerwacje utworzone przez gości i wirtualnych konsultantów.",
      action: () => navigate("reservations"),
      view: "reservations",
      navLabel: "Rezerwacje",
    },
    {
      title: "Podsumowania rozmów",
      description: "Transkrypcje i nagrania rozmów asystentów oraz rezerwacje czekające na Twoje potwierdzenie.",
      action: () => navigate("callsSummary"),
      view: "callsSummary",
      navLabel: "Rozmowy",
    },
    {
      title: "Raporty",
      description: "Przebieg każdej rozmowy z krótkim podsumowaniem, które powstaje automatycznie po jej zakończeniu.",
      action: () => navigate("reports"),
      view: "reports",
      navLabel: "Raporty",
    },
    {
      title: "Serwis sprzątający",
      description: "Wybierz, które budynki sprząta każda z przypisanych do Ciebie osób.",
      action: () => navigate("cleaners"),
      view: "cleaners",
      navLabel: "Serwis sprzątający",
    },
    {
      title: "Lekarze",
      description: "Lokalizacje i godziny pracy lekarzy oraz ich konta z podglądem systemu.",
      action: () => navigate("doctors"),
      view: "doctors",
      navLabel: "Lekarze",
    },
  ];

  const doctorDescriptions = {
    locations: "Gabinety na mapie, godziny przyjęć, lekarze i usługi.",
    reservations: "Umówione wizyty we wszystkich lokalizacjach gabinetu.",
    callsSummary: "Transkrypcje i nagrania rozmów asystenta z pacjentami.",
    reports: "Przebieg każdej rozmowy z krótkim podsumowaniem i kartą pacjenta.",
  };

  // Kafelki i zakładki tylko dla widoków dostępnych dla roli i włączonych modułów.
  let features = $derived(allFeatures().filter((feature) => viewAllowed(feature.view)));

  function allFeatures() {
    const cleaningBadge = roomsToClean ? `${roomsToClean} do posprzątania` : null;

    if (isCleaner) {
      return [
        {
          title: "Pokoje do posprzątania",
          description: "Lista pokoi po wymeldowaniu gości. Oznacz pokój, gdy jest gotowy na kolejny pobyt.",
          action: () => navigate("cleaning"),
      view: "cleaning",
      navLabel: "Pokoje",
          badge: cleaningBadge,
        },
        {
          title: "Historia sprzątania",
          description: "Pokoje, które zostały przez Ciebie posprzątane - z możliwością cofnięcia pomyłki.",
          action: () => navigate("cleaningHistory"),
      view: "cleaningHistory",
      navLabel: "Historia",
        },
        {
          title: "Zarządzanie kontem",
          description: "Zmień swoje imię i nazwisko lub hasło.",
          action: () => navigate("account"),
      view: "account",
      navLabel: "Konto",
        },
      ];
    }

    if (isAdmin) {
      return [
        ...managerFeatures,
        {
          title: "Sprzątanie",
          description: "Stan pokoi w Twoich obiektach i dziennik pracy serwisu sprzątającego.",
          action: () => navigate("cleaning"),
          view: "cleaning",
          navLabel: "Sprzątanie",
          badge: cleaningBadge,
        },
        {
          title: "Panel administratora",
          description: "Zarządzaj użytkownikami, ich rolami i przypisaniem serwisu sprzątającego.",
          action: () => navigate("admin"),
      view: "admin",
      navLabel: "Administrator",
        },
      ];
    }

    if (isDoctor) {
      return managerFeatures
        .filter((feature) => doctorDescriptions[feature.view])
        .map(({ title, action, view, navLabel }) => ({ title, action, view, navLabel, description: doctorDescriptions[view] }));
    }

    return managerFeatures;
  }

  // Zakładki w pasku nawigacji = te same pozycje co kafelki na stronie głównej, plus kalendarz.
  let navItems = $derived([
    ...features,
    ...(showCalendar ? [{ navLabel: "Kalendarz", view: calendarView, action: () => navigate(calendarView) }] : []),
  ]);

  // Podstrony należą do zakładki nadrzędnej (np. test asystenta -> Asystenci).
  const parentView = { assistantTest: "assistants", patientCard: "reports" };

  // Na wąskim ekranie pasek zakładek przewija się w poziomie - aktywna zakładka ma być widoczna.
  let navEl = $state();

  $effect(() => {
    activeView;
    const tab = navEl?.querySelector(".nav-tab.active");
    if (!tab) return;
    const overflowLeft = tab.offsetLeft - navEl.offsetLeft < navEl.scrollLeft;
    const overflowRight = tab.offsetLeft - navEl.offsetLeft + tab.offsetWidth > navEl.scrollLeft + navEl.clientWidth;
    if (overflowLeft || overflowRight) {
      navEl.scrollTo({ left: tab.offsetLeft - navEl.offsetLeft - (navEl.clientWidth - tab.offsetWidth) / 2 });
    }
  });

  let dashboardSubtitle = $derived(
    isCleaner
      ? "Sprawdź, które pokoje czekają na sprzątanie, i oznaczaj wykonaną pracę."
      : isDoctor
        ? "Przeglądasz system gabinetu. Zmiany może wprowadzać tylko właściciel."
        : "Zarządzaj lokalizacjami, wirtualnymi konsultantami i rezerwacjami w jednym miejscu.",
  );


  function displayName(u) {
    if (u.full_name && u.full_name.trim()) return capitalizeName(u.full_name);
    return capitalizeName(u.email.split("@")[0]);
  }

  const weekdayLabels = ["Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd"];
  const monthNames = [
    "Styczeń", "Luty", "Marzec", "Kwiecień", "Maj", "Czerwiec",
    "Lipiec", "Sierpień", "Wrzesień", "Październik", "Listopad", "Grudzień",
  ];

  function buildCalendar(date) {
    const year = date.getFullYear();
    const month = date.getMonth();
    const startWeekday = (new Date(year, month, 1).getDay() + 6) % 7; // Pn = 0
    const daysInMonth = new Date(year, month + 1, 0).getDate();

    const cells = [];
    for (let i = 0; i < startWeekday; i++) cells.push(null);
    for (let day = 1; day <= daysInMonth; day++) cells.push(day);
    while (cells.length % 7 !== 0) cells.push(null);

    const weeks = [];
    for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));

    return { weeks, monthLabel: `${monthNames[month]} ${year}` };
  }

  const today = new Date();
  const calendar = buildCalendar(today);
  const todayNumber = today.getDate();
</script>

{#if loginTransition}
  <div
    class="curtain"
    class:cover={loginTransition === "cover"}
    class:reveal={loginTransition === "reveal"}
    aria-hidden="true"
  >
    <span class="curtain-layer curtain-layer-1"></span>
    <span class="curtain-layer curtain-layer-2"></span>
    <span class="curtain-layer curtain-layer-3">
      <span class="curtain-mark">
        <span class="curtain-logo">Train<span class="highlight">Me</span></span>
        <span class="curtain-bar"></span>
      </span>
    </span>
  </div>
{/if}

<!-- Ekran logowania jest pełnoekranowy i ma własne logo oraz przełącznik motywu. -->
{#if (checkingSession || user) && !inConfigurator && !isDemo && !isSystemAdmin}
<header class:entering>
  <button class="logo" onclick={goHome}>Train<span class="highlight">Me</span></button>
  {#if user}
    <nav class="nav-tabs" aria-label="Główna nawigacja" bind:this={navEl}>
      {#each navItems as item (item.view)}
        <button
          type="button"
          class="nav-tab"
          class:active={(parentView[activeView] ?? activeView) === item.view}
          aria-current={(parentView[activeView] ?? activeView) === item.view ? "page" : undefined}
          onclick={() => {
            closeMenu();
            item.action();
          }}
        >
          {item.navLabel}
          {#if item.badge && roomsToClean}<span class="nav-tab-badge">{roomsToClean}</span>{/if}
        </button>
      {/each}
    </nav>
  {/if}
  <div class="header-actions">
    <button
      type="button"
      class="theme-toggle"
      onclick={toggleTheme}
      aria-label={theme === "dark" ? "Włącz jasny motyw" : "Włącz ciemny motyw"}
      title={theme === "dark" ? "Jasny motyw" : "Ciemny motyw"}
    >
      <i class="fa-solid {theme === 'dark' ? 'fa-sun' : 'fa-moon'}"></i>
    </button>
  {#if user}
    <div class="user-menu">
      <button class="user-menu-trigger" onclick={toggleMenu}>
        <span class="user-greeting">Witaj,</span> <strong>{displayName(user)}</strong>
        <i class="fa-solid fa-chevron-down" class:open={menuOpen}></i>
      </button>

      {#if menuOpen}
        <button class="user-menu-overlay" aria-label="Zamknij menu" onclick={closeMenu}></button>
        <div class="user-menu-dropdown">
          <span class="user-menu-role">{roleLabels[role] ?? role}</span>
          {#if MANAGER_ROLE_KEYS.includes(role)}
            <button
              class="user-menu-item"
              onclick={() => {
                closeMenu();
                navigate("configurator");
              }}
            >
              Konfigurator systemu
            </button>
          {/if}
          <button
            class="user-menu-item"
            onclick={() => {
              closeMenu();
              navigate("account");
            }}
          >
            Zarządzaj kontem
          </button>
          <button
            class="user-menu-item"
            onclick={() => {
              closeMenu();
              handleLogout();
            }}
          >
            Wyloguj się
          </button>
        </div>
      {/if}
    </div>
  {/if}
  </div>
</header>
{/if}

{#if sessionExpired && !user}
  <div class="session-banner" role="alert" transition:fly={{ y: -20, duration: 250 }}>
    <i class="fa-solid fa-clock-rotate-left"></i>
    <div>
      <strong>Zostałeś wylogowany</strong>
      <span>Twoja sesja wygasła. Zaloguj się ponownie, aby kontynuować.</span>
    </div>
    <button type="button" class="session-banner-close" onclick={() => (sessionExpired = false)} aria-label="Zamknij">
      <i class="fa-solid fa-xmark"></i>
    </button>
  </div>
{/if}

{#if isDemo}
  <DemoApp account={user} onLogout={handleLogout} {theme} onToggleTheme={toggleTheme} />
{:else if isSystemAdmin}
  <SystemAdminApp {user} onLogout={handleLogout} {theme} onToggleTheme={toggleTheme} />
{:else}
<main class:dashboard-active={!!user} class:entering>
  {#if !checkingSession}
    {#if inConfigurator}
      <ConfiguratorPage
        userName={displayName(user)}
        onEnterSystem={enterSystem}
        onLogout={handleLogout}
        {theme}
        onToggleTheme={toggleTheme}
      />
    {:else if user && activeView === "assistants"}
      <AssistantsPage
        onBack={goHome}
        onOpenTest={() => navigate("assistantTest")}
        knowledgeEnabled={enabledModules.has("knowledge")}
        onOpenConfigurator={() => navigate("configurator")}
        {venue}
      />
    {:else if user && activeView === "assistantTest"}
      <AssistantTestPage onBack={() => navigate("assistants")} />
    {:else if user && activeView === "locations"}
      <LocationsPage
        onBack={goHome}
        cleaningEnabled={enabledModules.has("cleaning")}
        {venue}
        initialLocationId={urlIds.location}
        onAddDoctor={(id) => navigate("doctors", `?new=1&location=${id}`)}
        onOpenBusinessInfo={isDoctor ? null : () => navigate("businessInfo")}
      />
    {:else if user && activeView === "calendar"}
      {#if venue.unit === "slot"}
        <DayCalendarPage onBack={goHome} {venue} onOpenLocations={isDoctor ? null : () => navigate("locations")} />
      {:else}
        <CalendarPage onBack={goHome} showRoom={venue.use_rooms !== false} />
      {/if}
    {:else if user && activeView === "reservations"}
      <ReservationsPage onBack={goHome} {venue} />
    {:else if user && activeView === "callsSummary"}
      <CallsSummaryPage onBack={goHome} reservationsEnabled={enabledModules.has("reservations")} {venue} />
    {:else if user && activeView === "reports"}
      <ReportsPage
        onBack={goHome}
        {venue}
        initialCallId={urlIds.call}
        onOpenPatientCard={enabledModules.has("patient_cards")
          ? (booking) => navigate("patientCard", `?booking=${booking.id}`)
          : null}
      />
    {:else if user && activeView === "patientCard"}
      {#key urlIds.booking}
        <PatientCardPage
          bookingId={urlIds.booking}
          onBack={(callId) => navigate("reports", callId ? `?call=${callId}` : "")}
        />
      {/key}
    {:else if user && activeView === "cleaners"}
      <CleanersPage onBack={goHome} />
    {:else if user && activeView === "doctors"}
      <DoctorsPage
        onBack={goHome}
        startAdding={urlIds.adding}
        presetLocationId={urlIds.location}
        onOpenLocation={(id) => navigate("locations", `?location=${id}`)}
      />
    {:else if user && activeView === "admin"}
      <AdminPage currentUser={user} onBack={goHome} onUserUpdated={(updated) => (user = { ...user, ...updated })} />
    {:else if user && (activeView === "cleaning" || activeView === "cleaningHistory")}
      <CleaningPage
        tab={activeView === "cleaningHistory" ? "history" : "rooms"}
        {user}
        onBack={goHome}
        onTabChange={(tab) => navigate(tab === "history" ? "cleaningHistory" : "cleaning")}
      />
    {:else if user && activeView === "cleaningCalendar"}
      <CalendarPage cleaning onBack={goHome} />
    {:else if user && activeView === "businessInfo"}
      <BusinessInfoPage
        onBack={goHome}
        onAddDoctor={() => navigate("doctors", "?new=1")}
        onOpenLocation={enabledModules.has("venues") ? (id) => navigate("locations", `?location=${id}`) : null}
      />
    {:else if user && activeView === "account"}
      <AccountPage {user} onBack={goHome} onUserUpdated={(updated) => (user = updated)} />
    {:else if user}
      <div class="dashboard">
        <div class="dashboard-header">
          <h1>{firstVisit || isDoctor ? "Witaj" : "Witaj z powrotem"}, <span class="highlight">{displayName(user).split(" ")[0]}</span></h1>
          <p>{dashboardSubtitle}</p>
        </div>

        {#if isCleaner && !user.employer_id}
          <div class="dashboard-notice">
            <i class="fa-solid fa-circle-info"></i>
            Twoje konto nie jest jeszcze przypisane do żadnego obiektu. Poproś administratora o przypisanie -
            wtedy pojawią się tu pokoje do posprzątania.
          </div>
        {/if}

        {#if doctorUnassigned}
          <div class="dashboard-notice">
            <i class="fa-solid fa-circle-info"></i>
            Twoje konto nie jest przypisane do żadnego gabinetu. Poproś właściciela gabinetu o dostęp.
          </div>
        {/if}

        {#if workspaceError && !isCleaner}
          <div class="dashboard-notice">
            <i class="fa-solid fa-circle-info"></i>
            {workspaceError}
          </div>
        {/if}

        <div class="feature-layout" class:no-calendar={!showCalendar}>
          <div class="feature-list">
            {#each features as feature, i}
              <button class="feature-tile" style="--i: {i}" onclick={feature.action}>
                <span class="tile-blob" aria-hidden="true"></span>
                <div class="tile-text">
                  <h3>{feature.title}</h3>
                  <p>{feature.description}</p>
                </div>
                {#if feature.badge}
                  <span class="feature-badge feature-badge-active">{feature.badge}</span>
                {/if}
              </button>
            {/each}

          </div>

          {#if showCalendar}
            <button class="calendar-tile" onclick={() => navigate(calendarView)}>
              <span class="tile-blob tile-blob-secondary" aria-hidden="true"></span>
              <div class="calendar-tile-header">
                <span class="tile-blob" aria-hidden="true"></span>
                <div class="tile-text">
                  <h3>Kalendarz</h3>
                  <p>{calendar.monthLabel}</p>
                </div>
              </div>
  
              <div class="mini-calendar">
                <div class="mini-calendar-row mini-calendar-weekdays">
                  {#each weekdayLabels as label}
                    <span>{label}</span>
                  {/each}
                </div>
                {#each calendar.weeks as week}
                  <div class="mini-calendar-row">
                    {#each week as day}
                      <span class="mini-calendar-day" class:today={day === todayNumber}>{day ?? ""}</span>
                    {/each}
                  </div>
                {/each}
              </div>
  
              <span class="calendar-cta">Przejdź do kalendarza <i class="fa-solid fa-arrow-right"></i></span>
            </button>
          {/if}
        </div>
      </div>
    {:else}
      {#key authCardKey}
        <AuthCard
          onLoggedIn={handleLoggedIn}
          leaving={loginTransition === "cover"}
          {theme}
          onToggleTheme={toggleTheme}
        />
      {/key}
    {/if}
  {/if}
</main>
{/if}

<style>
  header {
    display: flex;
    align-items: center;
    gap: 32px;
    padding: 20px 50px;
    background-color: var(--surface);
    border-bottom: 1px solid var(--border);
    position: sticky;
    top: 0;
    /* Ponad szufladami (950), banerami (1000) i panelami mapy - inaczej przykrywają menu użytkownika. */
    z-index: 1100;
  }

  .logo {
    background: none;
    border: none;
    padding: 0;
    font-family: inherit;
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.5px;
    cursor: pointer;
    color: var(--text-dark);
  }

  .header-actions {
    display: flex;
    align-items: center;
    gap: 16px;
    flex-shrink: 0;
    margin-left: auto;
  }

  .theme-toggle {
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 1px solid var(--border);
    background: none;
    color: var(--text-500);
    font-size: 14px;
    cursor: pointer;
    transition: background-color 0.2s ease, color 0.2s ease, border-color 0.2s ease;
  }

  .theme-toggle:hover {
    background: var(--pink-soft);
    border-color: var(--pink-border);
    color: var(--pink);
  }

  .user-menu {
    position: relative;
  }

  .nav-tabs {
    display: flex;
    align-items: center;
    gap: 4px;
    flex: 1;
    min-width: 0;
    overflow-x: auto;
    scrollbar-width: none;
  }

  .nav-tabs::-webkit-scrollbar {
    display: none;
  }

  .nav-tab {
    position: relative;
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: none;
    border: none;
    border-radius: 8px;
    padding: 8px 14px;
    font-family: inherit;
    font-size: 14px;
    font-weight: 600;
    color: var(--text-500);
    white-space: nowrap;
    cursor: pointer;
    transition: background-color 0.2s ease, color 0.2s ease;
  }

  .nav-tab:hover {
    background: var(--pink-soft);
    color: var(--pink);
  }

  .nav-tab.active {
    color: var(--pink);
    background: rgba(255, 82, 162, 0.1);
  }

  .nav-tab-badge {
    min-width: 18px;
    height: 18px;
    padding: 0 5px;
    border-radius: 999px;
    background: var(--pink);
    color: white;
    font-size: 11px;
    font-weight: 700;
    line-height: 18px;
    text-align: center;
  }

  .user-menu-trigger {
    display: flex;
    align-items: center;
    gap: 10px;
    background: none;
    border: none;
    font-size: 14px;
    color: var(--text-800);
    cursor: pointer;
    padding: 6px 0;
  }

  .user-menu-trigger i {
    font-size: 11px;
    color: var(--text-300);
    transition: transform 0.2s ease;
  }

  .user-menu-trigger i.open {
    transform: rotate(180deg);
  }

  .user-menu-overlay {
    position: fixed;
    inset: 0;
    background: transparent;
    border: none;
    z-index: 900;
    cursor: default;
  }

  .user-menu-dropdown {
    position: absolute;
    top: calc(100% + 10px);
    right: 0;
    min-width: 200px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.08);
    padding: 8px;
    display: flex;
    flex-direction: column;
    gap: 2px;
    z-index: 901;
  }

  .user-menu-item {
    background: none;
    border: none;
    text-align: left;
    padding: 10px 12px;
    border-radius: 6px;
    font-size: 14px;
    font-weight: 600;
    color: var(--pink);
    cursor: pointer;
    transition: background-color 0.2s;
  }

  .user-menu-item:hover {
    background-color: var(--pink-soft);
  }

  main {
    min-height: calc(100vh - 82px);
    display: flex;
    justify-content: center;
    align-items: center;
    text-align: center;
    padding: 60px clamp(20px, 4vw, 60px);
  }

  main.dashboard-active {
    align-items: flex-start;
    text-align: left;
    /* Zalogowany widok: treść zaczyna się tuż pod nagłówkiem, bez dużego pustego odstępu. */
    padding-top: 28px;
    padding-bottom: 48px;
  }

  .dashboard {
    width: 100%;
    max-width: none;
    margin: 0 auto;
  }

  .dashboard-header h1 {
    font-size: 40px;
    font-weight: 700;
    margin-bottom: 10px;
  }

  .dashboard-header p {
    color: var(--text-500);
    font-size: 16px;
    margin-bottom: 40px;
  }

  .feature-layout {
    display: grid;
    grid-template-columns: 1.15fr 1fr;
    gap: 24px;
    align-items: stretch;
  }

  .feature-layout.no-calendar {
    grid-template-columns: 1fr;
  }

  .feature-list {
    display: flex;
    flex-direction: column;
    gap: 20px;
  }

  .feature-tile,
  .calendar-tile {
    position: relative;
    border: 1px solid var(--border);
    background-color: var(--surface);
    border-radius: 12px;
    transition: transform 0.3s ease, box-shadow 0.3s ease;
    overflow: hidden;
  }

  .feature-tile:not(.disabled),
  .calendar-tile {
    cursor: pointer;
  }

  .feature-tile:not(.disabled):hover,
  .calendar-tile:hover {
    transform: translateY(-5px);
    box-shadow: 0 10px 20px rgba(0, 0, 0, 0.05);
  }

  .feature-tile {
    display: flex;
    align-items: center;
    padding: 26px 30px;
    flex: 1;
    width: 100%;
    font: inherit;
    text-align: left;
  }

  .tile-blob {
    position: absolute;
    top: -25px;
    left: -25px;
    width: 90px;
    height: 90px;
    border-radius: 50%;
    background: var(--pink);
    filter: blur(20px);
    opacity: 0.35;
    pointer-events: none;
    user-select: none;
  }

  .tile-text {
    position: relative;
    z-index: 1;
  }

  .tile-text h3 {
    font-size: 19px;
    margin-bottom: 6px;
  }

  .tile-text p {
    color: var(--text-500);
    font-size: 14px;
  }

  .feature-badge {
    position: absolute;
    top: 18px;
    right: 20px;
    z-index: 1;
    font-size: 11px;
    font-weight: 600;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
    background: var(--surface-3);
    padding: 4px 10px;
    border-radius: 999px;
  }

  .feature-badge-active {
    color: var(--pink);
    background: var(--pink-soft);
  }

  .session-banner {
    position: fixed;
    top: 90px;
    left: 50%;
    translate: -50% 0;
    z-index: 1000;
    display: flex;
    align-items: center;
    gap: 14px;
    width: min(480px, calc(100vw - 32px));
    background: var(--surface);
    border: 1px solid var(--pink-border);
    border-left: 4px solid var(--pink);
    border-radius: 10px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.12);
    padding: 14px 16px;
    text-align: left;
  }

  .session-banner > i {
    color: var(--pink);
    font-size: 20px;
  }

  .session-banner > div {
    display: flex;
    flex-direction: column;
    flex: 1;
    font-size: 13.5px;
    color: var(--text-500);
  }

  .session-banner strong {
    color: var(--text-dark);
    font-size: 15px;
  }

  .session-banner-close {
    background: none;
    border: none;
    color: var(--text-300);
    cursor: pointer;
    padding: 4px;
  }

  .session-banner-close:hover {
    color: var(--pink);
  }

  .dashboard-notice {
    display: flex;
    align-items: center;
    gap: 12px;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    color: var(--pink-text);
    border-radius: 10px;
    padding: 14px 18px;
    font-size: 14px;
    margin-bottom: 24px;
  }

  .user-menu-role {
    padding: 6px 12px 8px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
    border-bottom: 1px solid var(--border-soft);
    margin-bottom: 4px;
  }

  .calendar-tile {
    padding: 30px;
    display: flex;
    flex-direction: column;
    width: 100%;
    font: inherit;
    text-align: left;
    color: inherit;
  }

  .calendar-tile-header {
    position: relative;
    display: flex;
    align-items: center;
    margin-bottom: 24px;
  }

  .calendar-tile-header .tile-blob {
    width: 140px;
    height: 140px;
    top: -40px;
    left: -40px;
  }

  .tile-blob-secondary {
    top: auto;
    left: auto;
    bottom: -70px;
    right: -70px;
    width: 220px;
    height: 220px;
    opacity: 0.12;
  }

  .mini-calendar {
    position: relative;
    z-index: 1;
    flex: 1;
  }

  .mini-calendar-row {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 4px;
    margin-bottom: 6px;
  }

  .mini-calendar-weekdays span {
    text-align: center;
    font-size: 11px;
    font-weight: 600;
    color: var(--text-300);
    text-transform: uppercase;
  }

  .mini-calendar-day {
    display: flex;
    align-items: center;
    justify-content: center;
    aspect-ratio: 1;
    border-radius: 8px;
    font-size: 13px;
    color: var(--text-800);
  }

  .mini-calendar-day.today {
    background: var(--pink);
    color: white;
    font-weight: 700;
  }

  .calendar-cta {
    position: relative;
    z-index: 1;
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin-top: 24px;
    color: var(--pink);
    font-size: 14px;
    font-weight: 600;
  }

  /* ---------- Przejście po zalogowaniu ---------- */

  .curtain {
    position: fixed;
    inset: 0;
    z-index: 3000;
    overflow: hidden;
  }

  .curtain-layer {
    position: absolute;
    inset: 0;
    transform: translateX(101%);
    will-change: transform;
  }

  .curtain-layer-1 {
    background: #ff52a2;
  }

  .curtain-layer-2 {
    background: #7a2bd6;
  }

  .curtain-layer-3 {
    display: flex;
    align-items: center;
    justify-content: center;
    background: #0b0b11;
  }

  .curtain.cover .curtain-layer {
    animation: curtain-in 0.75s cubic-bezier(0.83, 0, 0.17, 1) both;
  }

  .curtain.reveal .curtain-layer {
    animation: curtain-out 0.75s cubic-bezier(0.83, 0, 0.17, 1) both;
  }

  .curtain.cover .curtain-layer-2,
  .curtain.reveal .curtain-layer-2 {
    animation-delay: 0.1s;
  }

  .curtain.cover .curtain-layer-3,
  .curtain.reveal .curtain-layer-1 {
    animation-delay: 0.2s;
  }

  @keyframes curtain-in {
    from {
      transform: translateX(101%);
    }
    to {
      transform: none;
    }
  }

  @keyframes curtain-out {
    from {
      transform: none;
    }
    to {
      transform: translateX(-101%);
    }
  }

  .curtain-mark {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 18px;
    color: #fff;
  }

  .curtain-logo {
    font-size: clamp(40px, 6vw, 72px);
    font-weight: 700;
    letter-spacing: -2px;
    animation: mark-in 0.6s cubic-bezier(0.16, 1, 0.3, 1) 0.55s both;
  }

  .curtain-bar {
    width: 160px;
    height: 3px;
    border-radius: 99px;
    background: linear-gradient(90deg, #ff52a2, #b99bff);
    transform-origin: left;
    animation: bar-in 0.55s cubic-bezier(0.83, 0, 0.17, 1) 0.6s both;
  }

  .curtain.reveal .curtain-logo,
  .curtain.reveal .curtain-bar {
    animation: none;
  }

  @keyframes mark-in {
    from {
      opacity: 0;
      transform: translateY(24px) scale(0.94);
      filter: blur(10px);
    }
    to {
      opacity: 1;
      transform: none;
      filter: none;
    }
  }

  @keyframes bar-in {
    from {
      transform: scaleX(0);
    }
    to {
      transform: none;
    }
  }

  header.entering {
    animation: header-in 0.9s cubic-bezier(0.16, 1, 0.3, 1) 0.3s both;
  }

  @keyframes header-in {
    from {
      opacity: 0;
      transform: translateY(-100%);
    }
    to {
      opacity: 1;
      transform: none;
    }
  }

  main.entering > :global(:not(.dashboard)),
  main.entering .dashboard-header h1,
  main.entering .dashboard-header p,
  main.entering .dashboard-notice,
  main.entering .feature-tile,
  main.entering .calendar-tile {
    animation: rise-in 0.9s cubic-bezier(0.16, 1, 0.3, 1) both;
    animation-delay: 0.45s;
  }

  main.entering .dashboard-header p {
    animation-delay: 0.53s;
  }

  main.entering .dashboard-notice {
    animation-delay: 0.6s;
  }

  main.entering .feature-tile {
    animation-delay: calc(0.62s + var(--i) * 70ms);
  }

  main.entering .calendar-tile {
    animation-name: rise-in-scale;
    animation-delay: 0.72s;
  }

  @keyframes rise-in {
    from {
      opacity: 0;
      transform: translateY(28px);
      filter: blur(8px);
    }
    to {
      opacity: 1;
      transform: none;
      filter: none;
    }
  }

  @keyframes rise-in-scale {
    from {
      opacity: 0;
      transform: translateY(28px) scale(0.96);
      filter: blur(8px);
    }
    to {
      opacity: 1;
      transform: none;
      filter: none;
    }
  }

  @media (max-width: 860px) {
    .feature-layout {
      grid-template-columns: 1fr;
    }
  }

  @media (max-width: 768px) {
    /* Telefon: logo i menu konta w jednym wierszu, pod nimi przewijany poziomo pasek zakładek. */
    header {
      flex-wrap: wrap;
      gap: 6px 12px;
      padding: 10px 16px 8px;
    }

    .logo {
      font-size: 20px;
    }

    .nav-tabs {
      order: 3;
      flex: 0 0 calc(100% + 32px);
      /* Pasek sięga krawędzi ekranu - ucięta zakładka podpowiada, że da się go przewinąć. */
      margin: 0 -16px;
      padding: 0 16px;
    }

    .nav-tab {
      padding: 8px 12px;
    }

    .header-actions {
      gap: 10px;
      min-width: 0;
    }

    .user-greeting {
      display: none;
    }

    .user-menu-trigger strong {
      /* Na najwęższych ekranach nazwa ustępuje miejsca, żeby logo i menu zostały w jednym wierszu. */
      max-width: min(42vw, calc(100vw - 220px));
      overflow: hidden;
      text-overflow: ellipsis;
      white-space: nowrap;
    }

    .user-menu-item {
      padding: 12px;
    }

    main {
      min-height: calc(100dvh - 100px);
      padding: 20px 16px 40px;
      /* Siatka bezpieczeństwa: animacje wjazdu paneli nie mogą rozpychać strony w poziomie. */
      overflow-x: clip;
    }

    main.dashboard-active {
      padding-top: 20px;
      padding-bottom: 40px;
    }

    .dashboard-header h1 {
      font-size: 26px;
      line-height: 1.25;
      margin-bottom: 8px;
    }

    .dashboard-header p {
      font-size: 15px;
      margin-bottom: 24px;
    }

    .feature-layout {
      gap: 14px;
    }

    .feature-list {
      gap: 12px;
    }

    .feature-tile {
      flex: none;
      flex-direction: column;
      align-items: flex-start;
      gap: 10px;
      padding: 18px 20px;
    }

    .feature-badge {
      position: static;
    }

    .tile-text h3 {
      font-size: 17px;
    }

    .calendar-tile {
      padding: 20px;
    }

    .session-banner {
      top: 16px;
    }
  }
</style>
