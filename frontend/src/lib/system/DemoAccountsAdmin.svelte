<script>
  import { API_BASE } from "../api.js";
  import { formatDate } from "../format.js";

  // Konta pokazowe (osobne środowisko demo). Hasło generuje przeglądarka - backend dostaje je tylko po to,
  // żeby zapisać skrót, i nigdy go nie zwraca. Dane logowania przekazuje klientowi administrator.
  let accounts = $state([]);
  let loading = $state(true);
  let loadError = $state("");

  let form = $state({ email: "", label: "", password: "" });
  let formError = $state("");
  let saving = $state(false);
  let created = $state(null); // { email, password, expires_at } - tylko w pamięci karty, do skopiowania
  let copied = $state(false);

  const ALPHABET = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789";

  function generatePassword(length = 16) {
    const bytes = crypto.getRandomValues(new Uint32Array(length));
    return Array.from(bytes, (value) => ALPHABET[value % ALPHABET.length]).join("");
  }

  function resetForm() {
    form = { email: "", label: "", password: generatePassword() };
    formError = "";
  }

  async function load() {
    try {
      const res = await fetch(`${API_BASE}/api/system/demo-accounts`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      accounts = await res.json();
      loadError = "";
    } catch {
      loadError = "Nie udało się pobrać kont pokazowych.";
    } finally {
      loading = false;
    }
  }

  resetForm();
  load();

  function daysLeft(expiresAt) {
    const ms = new Date(expiresAt) - new Date();
    if (ms <= 0) return "wygasło";
    const days = Math.floor(ms / 86400000);
    const hours = Math.floor((ms % 86400000) / 3600000);
    return days > 0 ? `${days} d ${hours} h` : `${hours} h`;
  }

  function formatDateTime(iso) {
    return new Date(iso).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short" });
  }

  async function create(event) {
    event.preventDefault();
    formError = "";
    if (!/^\S+@\S+\.\S+$/.test(form.email.trim())) {
      formError = "Podaj poprawny adres e-mail.";
      return;
    }
    if (form.password.length < 12) {
      formError = "Hasło musi mieć co najmniej 12 znaków.";
      return;
    }
    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/system/demo-accounts`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: form.email.trim(), label: form.label.trim(), password: form.password }),
      });
      if (res.status === 409) {
        formError = "Ten adres e-mail jest już używany (w systemie albo przez inne konto pokazowe).";
        return;
      }
      if (!res.ok) {
        formError = "Nie udało się utworzyć konta. Sprawdź pola formularza.";
        return;
      }
      const account = await res.json();
      accounts = [...accounts, account].sort((a, b) => a.expires_at.localeCompare(b.expires_at));
      created = { email: account.email, password: form.password, expires_at: account.expires_at };
      copied = false;
      resetForm();
    } catch {
      formError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }

  async function copyCredentials() {
    const text = `Login: ${created.email}\nHasło: ${created.password}\nKonto ważne do: ${formatDateTime(created.expires_at)}`;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch {
      formError = "Nie udało się skopiować - zaznacz dane ręcznie.";
    }
  }

  async function remove(account) {
    if (!confirm(`Usunąć konto pokazowe ${account.email} razem z jego danymi?`)) return;
    try {
      const res = await fetch(`${API_BASE}/api/system/demo-accounts/${account.id}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!res.ok) throw new Error(String(res.status));
      accounts = accounts.filter((item) => item.id !== account.id);
      if (preview?.account.id === account.id) preview = null;
    } catch {
      loadError = "Nie udało się usunąć konta pokazowego.";
    }
  }

  // Podgląd konta (tylko do odczytu): asystent, lokal i rezerwacje.
  let preview = $state(null);
  let previewLoading = $state(null);

  async function openPreview(account) {
    previewLoading = account.id;
    try {
      const res = await fetch(`${API_BASE}/api/system/demo-accounts/${account.id}`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      preview = await res.json();
    } catch {
      loadError = "Nie udało się pobrać podglądu konta.";
    } finally {
      previewLoading = null;
    }
  }
</script>

<section class="demo-admin">
  <h2>Konta pokazowe</h2>
  <p class="muted">
    Osobne środowisko demo: jeden asystent, jeden lokal i kalendarz - bez dostępu do danych systemu. Konto działa
    7 dni, potem jest usuwane razem z danymi. Dane logowania przekazujesz klientowi sam.
  </p>

  <form class="create" onsubmit={create}>
    <label class="field">
      <span>E-mail (login)</span>
      <input type="email" maxlength="254" bind:value={form.email} placeholder="klient@firma.pl" />
    </label>
    <label class="field">
      <span>Opis (widoczny w demo)</span>
      <input type="text" maxlength="120" bind:value={form.label} placeholder="np. Hotel Zielony" />
    </label>
    <label class="field">
      <span>Hasło</span>
      <span class="password-row">
        <input type="text" maxlength="128" bind:value={form.password} autocomplete="off" spellcheck="false" />
        <button type="button" class="btn-secondary" onclick={() => (form.password = generatePassword())} title="Wygeneruj nowe">
          <i class="fa-solid fa-rotate"></i>
        </button>
      </span>
    </label>
    <button type="submit" class="btn-primary" disabled={saving}>{saving ? "Tworzenie..." : "Utwórz konto"}</button>
  </form>
  {#if formError}<div class="form-error">{formError}</div>{/if}

  {#if created}
    <div class="credentials">
      <div>
        <strong>Dane do przekazania klientowi</strong>
        <span class="muted small">Hasło jest widoczne tylko teraz - nie da się go później odczytać.</span>
        <code>Login: {created.email}<br />Hasło: {created.password}<br />Ważne do: {formatDateTime(created.expires_at)}</code>
      </div>
      <div class="credential-actions">
        <button type="button" class="btn-secondary" onclick={copyCredentials}>
          <i class="fa-regular fa-copy"></i> {copied ? "Skopiowano" : "Kopiuj"}
        </button>
        <button type="button" class="link-btn" onclick={() => (created = null)}>Zamknij</button>
      </div>
    </div>
  {/if}

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <div class="form-error">{loadError}</div>
  {:else if accounts.length === 0}
    <p class="muted">Brak aktywnych kont pokazowych.</p>
  {:else}
    <div class="table-wrap">
      <table>
        <thead>
          <tr><th>Login</th><th>Opis</th><th>Utworzone</th><th>Pozostało</th><th></th></tr>
        </thead>
        <tbody>
          {#each accounts as account (account.id)}
            <tr>
              <td>{account.email}</td>
              <td>{account.label || "—"}</td>
              <td>{formatDateTime(account.created_at)}{account.created_by ? ` · ${account.created_by}` : ""}</td>
              <td>{daysLeft(account.expires_at)}</td>
              <td class="actions">
                <button
                  type="button"
                  class="icon-btn"
                  onclick={() => openPreview(account)}
                  disabled={previewLoading === account.id}
                  aria-label={`Podgląd ${account.email}`}
                  title="Podgląd"
                >
                  <i class="fa-solid fa-eye"></i>
                </button>
                <button type="button" class="icon-btn" onclick={() => remove(account)} aria-label={`Usuń ${account.email}`}>
                  <i class="fa-solid fa-trash"></i>
                </button>
              </td>
            </tr>
          {/each}
        </tbody>
      </table>
    </div>
  {/if}

  {#if preview}
    <div class="preview">
      <div class="preview-head">
        <div>
          <span class="muted small">Podgląd konta pokazowego (tylko do odczytu)</span>
          <h3>{preview.account.label || preview.account.email}</h3>
          <span class="muted small">{preview.account.email} · pozostało {daysLeft(preview.account.expires_at)}</span>
        </div>
        <button type="button" class="icon-btn" onclick={() => (preview = null)} aria-label="Zamknij podgląd">
          <i class="fa-solid fa-xmark"></i>
        </button>
      </div>
      <div class="preview-grid">
        <div class="preview-card">
          <h4><i class="fa-solid fa-headset"></i> Asystent</h4>
          {#if preview.assistant}
            <p><strong>{preview.assistant.name}</strong> · {preview.assistant.voice}</p>
            <p class="muted small">Powitanie: „{preview.assistant.greeting || "W czym mogę pomóc?"}”</p>
            {#if preview.assistant.traits}<p class="muted small">{preview.assistant.traits}</p>{/if}
          {:else}
            <p class="muted">Brak asystenta.</p>
          {/if}
        </div>
        <div class="preview-card">
          <h4><i class="fa-solid fa-building"></i> Lokal</h4>
          {#if preview.location}
            <p><strong>{preview.location.name}</strong>{preview.location.address ? ` · ${preview.location.address}` : ""}</p>
            <p class="muted small">do {preview.location.capacity} os. · {preview.location.price} zł za noc</p>
          {:else}
            <p class="muted">Brak lokalu.</p>
          {/if}
        </div>
        <div class="preview-card">
          <h4><i class="fa-solid fa-calendar-days"></i> Rezerwacje ({preview.bookings.length})</h4>
          <ul>
            {#each preview.bookings.slice(0, 12) as booking (booking.id)}
              <li>{booking.guest_name} · {formatDate(booking.check_in)}–{formatDate(booking.check_out)}{booking.from_call ? " · asystent" : ""}</li>
            {:else}
              <li class="muted">Brak rezerwacji.</li>
            {/each}
          </ul>
          {#if preview.bookings.length > 12}<p class="muted small">…i {preview.bookings.length - 12} więcej</p>{/if}
        </div>
      </div>
    </div>
  {/if}
</section>

<style>
  .demo-admin {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  h2 {
    font-size: 22px;
    font-weight: 700;
  }

  .muted {
    color: var(--text-500);
  }

  .small {
    font-size: 12px;
  }

  .create {
    display: grid;
    grid-template-columns: 1.2fr 1fr 1.2fr auto;
    align-items: end;
    gap: 12px;
    padding: 16px 18px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 5px;
    font-size: 13px;
    font-weight: 600;
    min-width: 0;
  }

  .field input {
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

  .password-row {
    display: flex;
    gap: 6px;
  }

  .password-row input {
    font-family: ui-monospace, monospace;
  }

  .credentials {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    padding: 16px 18px;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    border-radius: 12px;
  }

  .credentials > div:first-child {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  code {
    font-family: ui-monospace, monospace;
    font-size: 14px;
    line-height: 1.7;
    user-select: all;
  }

  .credential-actions {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 8px;
  }

  .table-wrap {
    overflow-x: auto;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 14px;
  }

  th,
  td {
    padding: 10px 14px;
    text-align: left;
    border-bottom: 1px solid var(--border-soft);
  }

  th {
    font-size: 12px;
    color: var(--text-500);
    font-weight: 600;
  }

  .actions {
    text-align: right;
  }

  .icon-btn {
    background: none;
    border: none;
    color: var(--text-500);
    cursor: pointer;
    padding: 4px 6px;
  }

  .icon-btn:hover {
    color: var(--pink);
  }

  .preview {
    padding: 18px 20px;
    background: var(--surface);
    border: 1px solid var(--pink-border);
    border-radius: 12px;
  }

  .preview-head {
    display: flex;
    justify-content: space-between;
    align-items: flex-start;
    gap: 12px;
    margin-bottom: 14px;
  }

  .preview-head h3 {
    font-size: 18px;
    font-weight: 700;
  }

  .preview-grid {
    display: grid;
    grid-template-columns: repeat(3, minmax(0, 1fr));
    gap: 12px;
  }

  .preview-card {
    display: flex;
    flex-direction: column;
    gap: 6px;
    padding: 14px;
    border-radius: 10px;
    background: var(--surface-2);
    font-size: 14px;
  }

  .preview-card h4 {
    font-size: 14px;
    font-weight: 700;
  }

  .preview-card h4 i {
    color: var(--pink);
    margin-right: 4px;
  }

  .preview-card ul {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 3px;
    font-size: 13px;
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 10px 18px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
    white-space: nowrap;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-secondary {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 8px 12px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
  }

  .btn-secondary:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .link-btn {
    background: none;
    border: none;
    color: var(--text-500);
    font-family: inherit;
    font-size: 13px;
    cursor: pointer;
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
  }

  @media (max-width: 900px) {
    .create,
    .preview-grid {
      grid-template-columns: minmax(0, 1fr);
    }

    .credentials {
      flex-direction: column;
    }

    .credential-actions {
      flex-direction: row;
      align-items: center;
    }
  }
</style>
