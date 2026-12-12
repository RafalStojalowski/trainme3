<script>
  import { fade, fly } from "svelte/transition";
  import { cubicInOut } from "svelte/easing";
  import { API_BASE } from "./api.js";
  import { capitalizeName } from "./format.js";

  let { currentUser, onBack, onUserUpdated } = $props();

  const roleOptions = [
    { value: "administrator", label: "Administrator" },
    { value: "client", label: "Klient" },
    { value: "room_cleaner", label: "Serwis sprzątający" },
    { value: "doctor", label: "Lekarz" },
  ];
  const roleLabel = Object.fromEntries(roleOptions.map((option) => [option.value, option.label]));

  // Role pracowników - konto działa na danych pracodawcy.
  const isEmployee = (role) => role === "room_cleaner" || role === "doctor";

  let users = $state([]);
  let stats = $state(null);
  let loading = $state(true);
  let loadError = $state("");

  async function load() {
    try {
      const [usersRes, statsRes] = await Promise.all([
        fetch(`${API_BASE}/api/admin/users`, { credentials: "include" }),
        fetch(`${API_BASE}/api/admin/stats`, { credentials: "include" }),
      ]);
      if (!usersRes.ok) {
        loadError = "Nie udało się pobrać listy użytkowników.";
        return;
      }
      users = await usersRes.json();
      if (statsRes.ok) stats = await statsRes.json();
    } catch {
      loadError = "Nie udało się połączyć z serwerem.";
    } finally {
      loading = false;
    }
  }

  load();

  // ---------------------------------------------------------------------
  // Filtry
  // ---------------------------------------------------------------------

  let searchText = $state("");
  let roleFilter = $state("all");

  let filteredUsers = $derived.by(() => {
    const q = searchText.trim().toLowerCase();
    return users.filter((u) => {
      if (roleFilter !== "all" && u.role !== roleFilter) return false;
      if (q && !u.full_name.toLowerCase().includes(q) && !u.email.toLowerCase().includes(q)) return false;
      return true;
    });
  });

  function countByRole(role) {
    return users.filter((u) => u.role === role).length;
  }

  // Pracodawcą może być klient albo administrator.
  let employerOptions = $derived(users.filter((u) => !isEmployee(u.role) && u.id !== editingId));

  function formatDate(iso) {
    if (!iso) return "–";
    const [year, month, day] = iso.slice(0, 10).split("-");
    return `${day}.${month}.${year}`;
  }

  // ---------------------------------------------------------------------
  // Formularz (dodawanie / edycja)
  // ---------------------------------------------------------------------

  let formOpen = $state(false);
  let editingId = $state(null); // null = nowe konto
  let form = $state({ email: "", full_name: "", role: "client", employer_id: "", password: "" });
  let formError = $state("");
  let saving = $state(false);

  function openCreateForm() {
    editingId = null;
    form = { email: "", full_name: "", role: "room_cleaner", employer_id: "", password: "" };
    formError = "";
    formOpen = true;
  }

  function openEditForm(u) {
    editingId = u.id;
    form = { email: u.email, full_name: u.full_name, role: u.role, employer_id: u.employer_id ?? "", password: "" };
    formError = "";
    formOpen = true;
  }

  function closeForm() {
    formOpen = false;
  }

  let editingSelf = $derived(editingId === currentUser.id);

  async function submitForm(event) {
    event.preventDefault();
    formError = "";

    if (!form.full_name.trim()) {
      formError = "Podaj imię i nazwisko.";
      return;
    }
    if (form.password && form.password.length < 8) {
      formError = "Hasło musi mieć co najmniej 8 znaków.";
      return;
    }

    const payload = {
      full_name: form.full_name.trim(),
      role: form.role,
      employer_id: isEmployee(form.role) && form.employer_id !== "" ? Number(form.employer_id) : null,
    };
    if (form.password) payload.password = form.password;
    if (editingId === null) payload.email = form.email.trim();

    saving = true;
    try {
      const url = editingId === null ? `${API_BASE}/api/admin/users` : `${API_BASE}/api/admin/users/${editingId}`;
      const res = await fetch(url, {
        method: editingId === null ? "POST" : "PATCH",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (res.status === 409) {
        formError = "Konto z tym adresem e-mail już istnieje.";
        return;
      }
      if (!res.ok) {
        formError = "Nie udało się zapisać użytkownika. Sprawdź poprawność danych.";
        return;
      }
      const saved = await res.json();
      if (saved.id === currentUser.id) onUserUpdated(saved);
      await load();
      formOpen = false;
    } catch {
      formError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }

  async function deleteUser(u) {
    const extra =
      u.location_count > 0 ? ` Razem z kontem zostaną usunięte jego obiekty (${u.location_count}) i rezerwacje.` : "";
    if (!confirm(`Usunąć konto ${u.email}?${extra} Tej operacji nie można cofnąć.`)) return;

    const res = await fetch(`${API_BASE}/api/admin/users/${u.id}`, { method: "DELETE", credentials: "include" });
    if (!res.ok) {
      alert("Nie udało się usunąć użytkownika.");
      return;
    }
    await load();
  }

  $effect(() => {
    if (!formOpen) return;
    function onKeydown(event) {
      if (event.key === "Escape") closeForm();
    }
    window.addEventListener("keydown", onKeydown);
    return () => window.removeEventListener("keydown", onKeydown);
  });
</script>

<div class="admin-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <div>
      <h1>Panel <span class="highlight">administratora</span></h1>
      <p>Zarządzaj kontami, rolami i przypisaniem serwisu sprzątającego do obiektów.</p>
    </div>
    <button type="button" class="btn-add" onclick={openCreateForm}>
      <i class="fa-solid fa-plus"></i> Nowy użytkownik
    </button>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <div class="form-error">{loadError}</div>
  {:else}
    {#if stats}
      <div class="stats-row">
        <div class="stat-tile"><span class="stat-value">{stats.users}</span><span class="stat-label">Użytkownicy</span></div>
        <div class="stat-tile"><span class="stat-value">{stats.locations}</span><span class="stat-label">Lokalizacje</span></div>
        <div class="stat-tile"><span class="stat-value">{stats.resources}</span><span class="stat-label">Pokoje</span></div>
        <div class="stat-tile"><span class="stat-value">{stats.bookings}</span><span class="stat-label">Rezerwacje</span></div>
      </div>
    {/if}

    <div class="toolbar">
      <div class="chip-row">
        <button type="button" class="chip" class:active={roleFilter === "all"} onclick={() => (roleFilter = "all")}>
          Wszyscy <span class="chip-count">{users.length}</span>
        </button>
        {#each roleOptions as option (option.value)}
          <button
            type="button"
            class="chip"
            class:active={roleFilter === option.value}
            onclick={() => (roleFilter = option.value)}
          >
            {option.label} <span class="chip-count">{countByRole(option.value)}</span>
          </button>
        {/each}
      </div>
      <div class="search-input">
        <i class="fa-solid fa-magnifying-glass"></i>
        <input type="text" placeholder="Szukaj po nazwisku lub e-mailu..." bind:value={searchText} aria-label="Szukaj użytkownika" />
      </div>
    </div>

    {#if filteredUsers.length === 0}
      <div class="empty-state">Brak użytkowników spełniających kryteria.</div>
    {:else}
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th>Użytkownik</th>
              <th>Rola</th>
              <th>Pracuje dla</th>
              <th>Obiekty</th>
              <th>Utworzono</th>
              <th aria-label="Akcje"></th>
            </tr>
          </thead>
          <tbody>
            {#each filteredUsers as u (u.id)}
              <tr>
                <td>
                  <span class="user-name">
                    {capitalizeName(u.full_name) || "–"}
                    {#if u.id === currentUser.id}<span class="you-badge">Ty</span>{/if}
                  </span>
                  <span class="user-email">{u.email}</span>
                </td>
                <td><span class="role-badge role-{u.role}">{roleLabel[u.role] ?? u.role}</span></td>
                <td data-label="Pracuje dla">
                  {#if !isEmployee(u.role)}
                    <span class="muted">–</span>
                  {:else if u.employer_name}
                    {capitalizeName(u.employer_name)}
                  {:else}
                    <span class="warning-text"><i class="fa-solid fa-triangle-exclamation"></i> Nie przypisano</span>
                  {/if}
                </td>
                <td data-label="Obiekty">{isEmployee(u.role) ? "–" : u.location_count}</td>
                <td data-label="Utworzono">{formatDate(u.created_at)}</td>
                <td class="actions">
                  <button type="button" class="icon-btn" onclick={() => openEditForm(u)} aria-label={`Edytuj ${u.email}`}>
                    <i class="fa-solid fa-pen"></i>
                  </button>
                  <button
                    type="button"
                    class="icon-btn danger"
                    onclick={() => deleteUser(u)}
                    disabled={u.id === currentUser.id}
                    aria-label={`Usuń ${u.email}`}
                  >
                    <i class="fa-solid fa-trash"></i>
                  </button>
                </td>
              </tr>
            {/each}
          </tbody>
        </table>
      </div>
    {/if}

  {/if}
</div>

{#if formOpen}
  <button
    type="button"
    class="drawer-backdrop"
    transition:fade={{ duration: 200 }}
    onclick={closeForm}
    aria-label="Zamknij formularz"
  ></button>

  <div class="drawer" transition:fly={{ x: 380, duration: 320, easing: cubicInOut }}>
    <button type="button" class="drawer-close" onclick={closeForm} aria-label="Zamknij">
      <i class="fa-solid fa-xmark"></i>
    </button>

    <h2>{editingId === null ? "Nowy użytkownik" : "Edytuj użytkownika"}</h2>

    <form onsubmit={submitForm}>
      {#if formError}<div class="form-error">{formError}</div>{/if}

      <div class="form-field">
        <label for="admin-email">Adres e-mail</label>
        <input
          id="admin-email"
          class="field-input"
          type="email"
          bind:value={form.email}
          required
          disabled={editingId !== null}
          autocomplete="off"
        />
      </div>

      <div class="form-field">
        <label for="admin-name">Imię i nazwisko</label>
        <input id="admin-name" class="field-input" type="text" bind:value={form.full_name} required maxlength="255" />
      </div>

      <div class="form-field">
        <label for="admin-role">Rola</label>
        <select id="admin-role" class="field-input" bind:value={form.role} disabled={editingSelf}>
          {#each roleOptions as option (option.value)}
            <option value={option.value}>{option.label}</option>
          {/each}
        </select>
        {#if editingSelf}
          <span class="field-hint">Nie możesz zmienić własnej roli.</span>
        {/if}
      </div>

      {#if isEmployee(form.role)}
        <div class="form-field">
          <label for="admin-employer">{form.role === "doctor" ? "Lekarz w gabinecie użytkownika" : "Sprząta obiekty użytkownika"}</label>
          <select id="admin-employer" class="field-input" bind:value={form.employer_id}>
            <option value="">– nie przypisano –</option>
            {#each employerOptions as option (option.id)}
              <option value={option.id}>{capitalizeName(option.full_name) || option.email} ({option.email})</option>
            {/each}
          </select>
          <span class="field-hint">
            {form.role === "doctor"
              ? "Lekarz przegląda dane tego konta bez możliwości zmian. Działa tylko, gdy konto jest skonfigurowane jako gabinet."
              : "Sprzątający widzi pokoje tylko w obiektach tego konta."}
          </span>
        </div>
      {/if}

      <div class="form-field">
        <label for="admin-password">{editingId === null ? "Hasło" : "Nowe hasło (opcjonalnie)"}</label>
        <input
          id="admin-password"
          class="field-input"
          type="password"
          bind:value={form.password}
          required={editingId === null}
          minlength="8"
          maxlength="128"
          autocomplete="new-password"
        />
        {#if editingId !== null}
          <span class="field-hint">Zostaw puste, aby nie zmieniać. Zmiana wyloguje to konto ze wszystkich urządzeń.</span>
        {/if}
      </div>

      <div class="form-actions">
        <button type="submit" class="btn-primary" disabled={saving}>
          {saving ? "Zapisywanie..." : editingId === null ? "Utwórz konto" : "Zapisz zmiany"}
        </button>
        <button type="button" class="btn-secondary" onclick={closeForm}>Anuluj</button>
      </div>
    </form>
  </div>
{/if}

<style>
  .admin-page {
    width: 100%;
    max-width: none;
    margin: 0 auto;
  }

  .back-link {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: none;
    border: none;
    color: var(--text-500);
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    margin-bottom: 24px;
    transition: color 0.2s;
  }

  .back-link:hover {
    color: var(--pink);
  }

  .page-header {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 20px;
    flex-wrap: wrap;
    margin-bottom: 28px;
  }

  .page-header h1 {
    font-size: 34px;
    font-weight: 700;
    margin-bottom: 8px;
  }

  .page-header p,
  .muted {
    color: var(--text-500);
  }

  .btn-add,
  .btn-primary {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 12px 22px;
    font-size: 15px;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.2s ease;
  }

  .btn-add:hover,
  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-primary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .btn-secondary {
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 12px 22px;
    font-size: 15px;
    font-family: inherit;
    cursor: pointer;
  }

  .btn-secondary:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .stats-row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 16px;
    margin-bottom: 24px;
  }

  .stat-tile {
    display: flex;
    flex-direction: column;
    gap: 2px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 18px 20px;
  }

  .stat-value {
    font-size: 28px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }

  .stat-label {
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
  }

  .toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
    margin-bottom: 16px;
  }

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-600);
    border-radius: 999px;
    padding: 7px 13px;
    font-size: 13px;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.2s ease, border-color 0.2s ease, color 0.2s ease;
  }

  .chip:hover {
    border-color: var(--pink);
  }

  .chip.active {
    background: var(--pink);
    border-color: var(--pink);
    color: white;
  }

  .chip-count {
    font-size: 11px;
    font-weight: 700;
    opacity: 0.75;
  }

  .search-input {
    display: flex;
    align-items: center;
    gap: 10px;
    background: var(--surface);
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    padding: 10px 12px;
    min-width: min(320px, 100%);
  }

  .search-input:focus-within {
    border-color: var(--pink);
  }

  .search-input i {
    color: var(--text-300);
    font-size: 13px;
  }

  .search-input input {
    border: none;
    outline: none;
    font-size: 14px;
    font-family: inherit;
    width: 100%;
  }

  .table-wrap {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow-x: auto;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 14px;
  }

  th {
    text-align: left;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
    padding: 14px 18px;
    border-bottom: 1px solid var(--border);
    white-space: nowrap;
  }

  td {
    padding: 14px 18px;
    border-bottom: 1px solid var(--border-soft);
    vertical-align: middle;
  }

  tbody tr:last-child td {
    border-bottom: none;
  }

  .user-name {
    display: flex;
    align-items: center;
    gap: 8px;
    font-weight: 700;
  }

  .user-email {
    font-size: 12.5px;
    color: var(--text-500);
  }

  .you-badge {
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    background: var(--surface-3);
    color: var(--text-500);
    border-radius: 999px;
    padding: 1px 8px;
  }

  .role-badge {
    display: inline-block;
    font-size: 12px;
    font-weight: 700;
    border-radius: 999px;
    padding: 3px 11px;
    white-space: nowrap;
    background: var(--surface-3);
    color: var(--text-600);
  }

  .role-administrator {
    background: var(--text-dark);
    color: var(--on-strong);
  }

  .role-doctor,
  .role-room_cleaner {
    background: var(--pink-soft);
    color: var(--pink-text);
  }

  .warning-text {
    color: var(--amber-strong);
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
  }

  .actions {
    text-align: right;
    white-space: nowrap;
  }

  .icon-btn {
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-600);
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
  }

  .icon-btn:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .icon-btn.danger:hover:not(:disabled) {
    border-color: var(--pink-text);
    color: var(--pink-text);
  }

  .icon-btn:disabled {
    opacity: 0.35;
    cursor: not-allowed;
  }

  .empty-state {
    padding: 50px 20px;
    text-align: center;
    background: var(--surface);
    border: 1px dashed var(--border-gray);
    border-radius: 12px;
    color: var(--text-300);
  }

  /* --- formularz w panelu bocznym --- */

  .drawer-backdrop {
    position: fixed;
    inset: 0;
    background: var(--scrim);
    border: none;
    z-index: 950;
    cursor: default;
  }

  .drawer {
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    width: min(440px, 100vw);
    background: var(--surface);
    box-shadow: -20px 0 40px rgba(0, 0, 0, 0.12);
    z-index: 951;
    padding: 30px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 18px;
    text-align: left;
  }

  .drawer h2 {
    font-size: 24px;
    font-weight: 700;
  }

  .drawer-close {
    align-self: flex-end;
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-500);
    cursor: pointer;
  }

  .drawer-close:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .form-field {
    margin-bottom: 16px;
  }

  .form-field label {
    display: block;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
    margin-bottom: 6px;
  }

  .field-input {
    width: 100%;
    padding: 12px 14px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    font-size: 15px;
    font-family: inherit;
    background: var(--surface);
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
    box-shadow: 0 0 0 1px var(--pink);
  }

  .field-input:disabled {
    background: var(--surface-3);
    color: var(--text-400);
  }

  .field-hint {
    display: block;
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-400);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
    margin-bottom: 16px;
  }

  .form-actions {
    display: flex;
    gap: 10px;
    margin-top: 8px;
  }

  @media (max-width: 640px) {
    .back-link {
      margin-bottom: 16px;
    }

    .page-header {
      gap: 14px;
      margin-bottom: 20px;
    }

    .page-header h1 {
      font-size: 26px;
      line-height: 1.25;
    }

    .page-header p {
      font-size: 15px;
    }

    .btn-add {
      width: 100%;
      justify-content: center;
      padding: 13px 22px;
    }

    .stats-row {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
      margin-bottom: 18px;
    }

    .stat-tile {
      padding: 14px 16px;
    }

    .stat-value {
      font-size: 24px;
    }

    .stat-label {
      font-size: 11px;
    }

    .toolbar {
      gap: 12px;
    }

    .search-input {
      width: 100%;
      padding: 12px;
    }

    /* Tabela zamienia się w listę kart: nazwa i rola u góry, pod nimi pary etykieta - wartość. */
    .table-wrap {
      overflow: visible;
    }

    table,
    tbody {
      display: block;
    }

    thead {
      display: none;
    }

    tr {
      display: grid;
      grid-template-columns: minmax(0, 1fr) auto;
      align-items: center;
      gap: 6px 12px;
      padding: 14px 16px;
      border-bottom: 1px solid var(--border-soft);
    }

    tbody tr:last-child {
      border-bottom: none;
    }

    td {
      padding: 0;
      border-bottom: none;
      min-width: 0;
    }

    td[data-label] {
      grid-column: 1 / -1;
      display: flex;
      align-items: baseline;
      justify-content: space-between;
      gap: 12px;
      font-size: 13.5px;
    }

    td[data-label]::before {
      content: attr(data-label);
      color: var(--text-400);
      font-size: 12.5px;
    }

    .user-name {
      flex-wrap: wrap;
    }

    .user-email {
      display: block;
      overflow-wrap: anywhere;
    }

    .actions {
      grid-column: 1 / -1;
      display: flex;
      justify-content: flex-end;
      gap: 8px;
      margin-top: 4px;
    }

    .icon-btn,
    .drawer-close {
      width: 40px;
      height: 40px;
    }

    /* Na telefonie formularz zajmuje cały ekran, razem z miejscem pod nagłówkiem strony. */
    .drawer-backdrop {
      z-index: 1150;
    }

    .drawer {
      z-index: 1151;
      width: 100vw;
      padding: 18px 18px 28px;
      gap: 14px;
    }

    .drawer h2 {
      font-size: 22px;
    }

    .field-input {
      padding: 13px 14px;
    }

    .form-actions > * {
      flex: 1;
      justify-content: center;
      padding: 13px 16px;
    }
  }
</style>
