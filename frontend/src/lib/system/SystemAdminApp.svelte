<script>
  import SystemOverview from "./SystemOverview.svelte";
  import DemoAccountsAdmin from "./DemoAccountsAdmin.svelte";

  // Panel administratora systemu - osobne strony (/system/...), bez widoków klienta.
  let { user, onLogout, theme = "light", onToggleTheme } = $props();

  const PAGES = [
    { key: "overview", path: "/system", label: "Przegląd", icon: "fa-chart-line" },
    { key: "demo", path: "/system/demo", label: "Konta demo", icon: "fa-user-clock" },
  ];

  function pageFromPath(pathname) {
    return PAGES.find((page) => page.path === pathname)?.key ?? "overview";
  }

  let page = $state(pageFromPath(window.location.pathname));

  if (!PAGES.some((item) => item.path === window.location.pathname)) {
    window.history.replaceState({}, "", "/system");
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
</script>

<div class="system-app">
  <header>
    <span class="logo">Train<span class="highlight">Me</span> <span class="badge">administrator systemu</span></span>
    <nav aria-label="Nawigacja administratora systemu">
      {#each PAGES as item (item.key)}
        <button type="button" class:active={page === item.key} aria-current={page === item.key ? "page" : undefined} onclick={() => go(item.key)}>
          <i class="fa-solid {item.icon}"></i> {item.label}
        </button>
      {/each}
    </nav>
    <div class="actions">
      <span class="user">{user.full_name || user.email}</span>
      <button type="button" class="icon-btn" onclick={onToggleTheme} aria-label={theme === "dark" ? "Włącz jasny motyw" : "Włącz ciemny motyw"}>
        <i class="fa-solid {theme === 'dark' ? 'fa-sun' : 'fa-moon'}"></i>
      </button>
      <button type="button" class="link-btn" onclick={onLogout}>Wyloguj się</button>
    </div>
  </header>

  <main>
    {#if page === "overview"}
      <SystemOverview />
    {:else}
      <DemoAccountsAdmin />
    {/if}
  </main>
</div>

<style>
  .system-app {
    min-height: 100vh;
    background: var(--bg-color);
  }

  header {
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
    background: var(--strong-bg);
    color: var(--on-strong);
    font-size: 12px;
    font-weight: 700;
    vertical-align: middle;
  }

  nav {
    display: flex;
    gap: 6px;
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
  }

  nav button.active {
    background: var(--pink-soft);
    color: var(--pink-text);
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .user {
    font-size: 14px;
    font-weight: 600;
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

  main {
    max-width: 1200px;
    margin: 0 auto;
    padding: 32px 24px 64px;
  }

  @media (max-width: 720px) {
    header {
      padding: 12px 16px;
    }

    .user {
      display: none;
    }

    nav {
      order: 3;
      width: 100%;
    }

    main {
      padding: 24px 16px 48px;
    }
  }
</style>
