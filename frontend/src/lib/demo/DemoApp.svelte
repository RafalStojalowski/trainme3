<script>
  import { untrack } from "svelte";
  import { API_BASE } from "../api.js";
  import DemoAssistant from "./DemoAssistant.svelte";
  import DemoLocation from "./DemoLocation.svelte";
  import DemoCalendar from "./DemoCalendar.svelte";
  import DemoCalls from "./DemoCalls.svelte";

  // Środowisko pokazowe - osobne strony (/demo/...) i osobne API (/api/demo), bez dostępu do systemu.
  let { account, onLogout, theme = "light", onToggleTheme } = $props();

  const PAGES = [
    { key: "assistant", path: "/demo", label: "Wirtualny asystent", icon: "fa-headset" },
    { key: "location", path: "/demo/location", label: "Lokal", icon: "fa-building" },
    { key: "calendar", path: "/demo/calendar", label: "Kalendarz", icon: "fa-calendar-days" },
    // Podstrona asystenta (odnośnik z sekcji statystyk) - bez własnej zakładki w menu.
    { key: "calls", path: "/demo/calls", label: "Historia rozmów", icon: "fa-clock-rotate-left", parent: "assistant" },
  ];
  let navPages = PAGES.filter((item) => !item.parent);
  let activeTab = $derived(PAGES.find((item) => item.key === page)?.parent ?? page);

  function pageFromPath(pathname) {
    return PAGES.find((page) => page.path === pathname)?.key ?? "assistant";
  }

  let page = $state(pageFromPath(window.location.pathname));

  // Konto pokazowe zawsze ląduje na swoich stronach - adres spoza /demo zamieniamy na stronę startową.
  if (!PAGES.some((item) => item.path === window.location.pathname)) {
    window.history.replaceState({}, "", "/demo");
  }

  function go(key) {
    page = key;
    const path = PAGES.find((item) => item.key === key).path;
    if (window.location.pathname !== path) window.history.pushState({}, "", path);
  }

  function onPopState() {
    page = pageFromPath(window.location.pathname);
  }

  $effect(() => {
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  });

  // Pierwsze logowanie: konfiguracja w dwóch krokach (asystent, lokal), potem zwykła wersja pokazowa.
  const SETUP_STEPS = ["Wirtualny asystent", "Lokal"];
  // Stan z chwili logowania - dalej zmienia go już tylko zakończenie konfiguracji.
  const configuredAtLogin = untrack(() => account.configured);
  let configured = $state(configuredAtLogin);
  let setupStep = $state(0);
  let finishing = $state(false);
  let setupError = $state("");

  if (!configuredAtLogin) {
    page = "assistant";
    window.history.replaceState({}, "", "/demo");
  }

  async function finishSetup() {
    finishing = true;
    setupError = "";
    try {
      const res = await fetch(`${API_BASE}/api/demo/setup/complete`, { method: "POST", credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      configured = true;
      go("calendar");
    } catch {
      setupError = "Nie udało się zakończyć konfiguracji. Spróbuj ponownie.";
    } finally {
      finishing = false;
    }
  }

  let daysLeft = $derived(Math.max(0, Math.ceil((new Date(account.expires_at) - new Date()) / 86400000)));
</script>

<div class="demo-app">
  <header class="demo-header">
    <span class="logo">Train<span class="highlight">Me</span> <span class="badge">wersja pokazowa</span></span>
    {#if configured}
      <nav aria-label="Nawigacja wersji pokazowej">
        {#each navPages as item (item.key)}
          <button type="button" class:active={activeTab === item.key} aria-current={activeTab === item.key ? "page" : undefined} onclick={() => go(item.key)}>
            <i class="fa-solid {item.icon}"></i> {item.label}
          </button>
        {/each}
      </nav>
    {:else}
      <span class="setup-label">Konfiguracja systemu</span>
    {/if}
    <div class="header-actions">
      <span class="expiry" title={`Konto ważne do ${new Date(account.expires_at).toLocaleString("pl-PL")}`}>
        <i class="fa-regular fa-clock"></i> {daysLeft === 1 ? "1 dzień" : `${daysLeft} dni`}
      </span>
      <button type="button" class="icon-btn" onclick={onToggleTheme} aria-label={theme === "dark" ? "Włącz jasny motyw" : "Włącz ciemny motyw"}>
        <i class="fa-solid {theme === 'dark' ? 'fa-sun' : 'fa-moon'}"></i>
      </button>
      <button type="button" class="link-btn" onclick={onLogout}>Wyloguj się</button>
    </div>
  </header>

  <main class="demo-main">
    {#if !configured}
      <div class="setup-intro">
        <h2>Skonfiguruj swój system</h2>
        <p class="muted">Dwa krótkie kroki - potem zobaczysz kalendarz rezerwacji. Wszystko zmienisz później.</p>
        <ol class="setup-steps">
          {#each SETUP_STEPS as label, index (label)}
            <li class:active={setupStep === index} class:done={setupStep > index}>
              <span class="step-no">{setupStep > index ? "✓" : index + 1}</span> {label}
            </li>
          {/each}
        </ol>
      </div>
      {#if setupStep === 0}
        <DemoAssistant setupMode onSaved={() => (setupStep = 1)} />
      {:else}
        <DemoLocation />
        <div class="setup-footer">
          <button type="button" class="btn-secondary" onclick={() => (setupStep = 0)} disabled={finishing}>
            <i class="fa-solid fa-arrow-left"></i> Wstecz
          </button>
          {#if setupError}<span class="setup-error">{setupError}</span>{/if}
          <button type="button" class="btn-primary" onclick={finishSetup} disabled={finishing}>
            {finishing ? "Zapisywanie..." : "Zakończ konfigurację"}
          </button>
        </div>
      {/if}
    {:else if page === "assistant"}
      <DemoAssistant onOpenHistory={() => go("calls")} />
    {:else if page === "calls"}
      <DemoCalls onBack={() => go("assistant")} />
    {:else if page === "location"}
      <DemoLocation />
    {:else}
      <DemoCalendar />
    {/if}
  </main>
</div>

<style>
  .demo-app {
    min-height: 100vh;
    background: var(--bg-color);
  }

  .demo-header {
    position: sticky;
    top: 0;
    z-index: 10;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px 24px;
    padding: 14px 28px;
    background: var(--surface);
    border-bottom: 1px solid var(--border);
  }

  .logo {
    font-size: 22px;
    font-weight: 800;
  }

  .badge {
    margin-left: 6px;
    padding: 3px 10px;
    border-radius: 999px;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    color: var(--pink-text);
    font-size: 12px;
    font-weight: 700;
    vertical-align: middle;
  }

  nav {
    display: flex;
    gap: 6px;
    overflow-x: auto;
  }

  nav button {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 8px 14px;
    border: none;
    border-radius: 8px;
    background: none;
    color: var(--text-500);
    font-family: inherit;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
  }

  nav button.active {
    background: var(--pink-soft);
    color: var(--pink-text);
  }

  .setup-label {
    font-size: 14px;
    font-weight: 700;
    color: var(--text-500);
  }

  .setup-intro {
    margin-bottom: 24px;
    padding: 18px 22px;
    background: var(--surface);
    border: 1px solid var(--pink-border);
    border-radius: 12px;
  }

  .setup-intro h2 {
    font-size: 20px;
    font-weight: 700;
  }

  .setup-steps {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    list-style: none;
    padding: 0;
    margin: 12px 0 0;
  }

  .setup-steps li {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 6px 14px 6px 6px;
    border: 1px solid var(--border);
    border-radius: 999px;
    font-size: 14px;
    font-weight: 600;
    color: var(--text-500);
  }

  .setup-steps li.active,
  .setup-steps li.done {
    color: var(--text-800);
  }

  .setup-steps li.active {
    border-color: var(--pink);
  }

  .step-no {
    display: grid;
    place-items: center;
    width: 22px;
    height: 22px;
    border-radius: 50%;
    background: var(--surface-2);
    font-size: 11px;
  }

  .setup-steps li.active .step-no,
  .setup-steps li.done .step-no {
    background: var(--pink);
    color: #fff;
  }

  .setup-footer {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-top: 20px;
    padding-top: 18px;
    border-top: 1px solid var(--border);
  }

  .setup-error {
    color: var(--pink-text);
    font-size: 14px;
  }

  .header-actions {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .expiry {
    font-size: 13px;
    color: var(--text-500);
  }

  .icon-btn,
  .link-btn {
    background: none;
    border: none;
    color: var(--text-500);
    font-family: inherit;
    font-size: 14px;
    cursor: pointer;
  }

  .icon-btn:hover,
  .link-btn:hover {
    color: var(--pink);
  }

  .demo-main {
    max-width: 1000px;
    margin: 0 auto;
    padding: 32px 24px 64px;
  }

  /* Wspólne elementy stron demo (komponenty w tym katalogu). */
  .demo-app :global(.page-title) {
    font-size: 30px;
    font-weight: 700;
    margin-bottom: 6px;
  }

  .demo-app :global(.muted) {
    color: var(--text-500);
  }

  .demo-app :global(.small) {
    font-size: 13px;
  }

  .demo-app :global(.card) {
    display: flex;
    flex-direction: column;
    gap: 14px;
    margin-top: 18px;
    padding: 20px 22px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
  }

  .demo-app :global(.card h2) {
    font-size: 17px;
    font-weight: 700;
  }

  .demo-app :global(.field) {
    display: flex;
    flex-direction: column;
    gap: 5px;
    font-size: 13px;
    font-weight: 600;
    min-width: 0;
  }

  .demo-app :global(.field input),
  .demo-app :global(.field select),
  .demo-app :global(.field textarea) {
    width: 100%;
    padding: 9px 11px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
    font-weight: 400;
  }

  .demo-app :global(.field textarea) {
    resize: vertical;
  }

  .demo-app :global(.row) {
    display: flex;
    gap: 12px;
  }

  .demo-app :global(.row > *) {
    flex: 1;
  }

  .demo-app :global(.actions) {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .demo-app :global(.btn-primary) {
    align-self: flex-start;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 10px 22px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
  }

  .demo-app :global(.btn-primary:hover:not(:disabled)) {
    background: var(--pink);
  }

  .demo-app :global(.btn-primary:disabled) {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .demo-app :global(.btn-secondary) {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 8px 14px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
  }

  .demo-app :global(.btn-secondary:hover) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .demo-app :global(.icon-action) {
    background: none;
    border: none;
    color: var(--text-500);
    padding: 6px;
    cursor: pointer;
  }

  .demo-app :global(.icon-action:hover) {
    color: var(--pink);
  }

  .demo-app :global(.form-error) {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
  }

  .demo-app :global(.saved) {
    font-size: 14px;
  }

  .demo-app :global(.saved i) {
    color: var(--pink);
  }

  @media (max-width: 720px) {
    .demo-header {
      padding: 12px 16px;
    }

    nav {
      order: 3;
      width: 100%;
    }

    .demo-main {
      padding: 24px 16px 48px;
    }

    .demo-app :global(.row) {
      flex-direction: column;
    }
  }
</style>
