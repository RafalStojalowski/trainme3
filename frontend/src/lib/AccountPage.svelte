<script>
  import { API_BASE } from "./api.js";
  import { capitalizeName } from "./format.js";

  import { untrack } from "svelte";

  let { user, onBack, onUserUpdated } = $props();

  // Pole startuje z bieżącą wartością; dalej żyje własnym życiem aż do zapisu.
  let fullName = $state(untrack(() => user.full_name ?? ""));
  let profileSaving = $state(false);
  let profileError = $state("");
  let profileSuccess = $state(false);

  let currentPassword = $state("");
  let newPassword = $state("");
  let confirmPassword = $state("");
  let passwordSaving = $state(false);
  let passwordError = $state("");
  let passwordSuccess = $state(false);

  async function saveProfile(event) {
    event.preventDefault();
    profileError = "";
    profileSuccess = false;

    if (!fullName.trim()) {
      profileError = "Imię i nazwisko nie może być puste.";
      return;
    }

    profileSaving = true;
    try {
      const res = await fetch(`${API_BASE}/api/auth/me`, {
        method: "PATCH",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ full_name: fullName.trim() }),
      });
      if (!res.ok) {
        profileError = "Nie udało się zapisać zmian.";
        return;
      }
      const updated = await res.json();
      fullName = updated.full_name;
      onUserUpdated(updated);
      profileSuccess = true;
    } catch {
      profileError = "Nie udało się połączyć z serwerem.";
    } finally {
      profileSaving = false;
    }
  }

  async function changePassword(event) {
    event.preventDefault();
    passwordError = "";
    passwordSuccess = false;

    if (newPassword !== confirmPassword) {
      passwordError = "Nowe hasła nie są takie same.";
      return;
    }

    passwordSaving = true;
    try {
      const res = await fetch(`${API_BASE}/api/auth/change-password`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
      });
      if (res.status === 400) {
        passwordError = "Obecne hasło jest nieprawidłowe.";
        return;
      }
      if (!res.ok) {
        passwordError = "Nie udało się zmienić hasła.";
        return;
      }
      currentPassword = "";
      newPassword = "";
      confirmPassword = "";
      passwordSuccess = true;
    } catch {
      passwordError = "Nie udało się połączyć z serwerem.";
    } finally {
      passwordSaving = false;
    }
  }
</script>

<div class="account-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <h1>Zarządzanie <span class="highlight">kontem</span></h1>
    <p>Zmień swoje dane oraz hasło do konta {user.email}.</p>
  </div>

  <div class="account-grid">
    <section class="account-card">
      <h2>Dane osobowe</h2>
      {#if profileError}<div class="form-error">{profileError}</div>{/if}
      {#if profileSuccess}<div class="form-success">Zapisano zmiany.</div>{/if}
      <form onsubmit={saveProfile}>
        <div class="form-field">
          <label for="account-name">Imię i nazwisko</label>
          <input
            id="account-name"
            class="field-input"
            type="text"
            bind:value={fullName}
            required
            maxlength="255"
            autocomplete="name"
          />
          {#if fullName.trim()}
            <span class="field-hint">Wyświetlane jako: {capitalizeName(fullName.trim())}</span>
          {/if}
        </div>
        <button class="btn-primary" type="submit" disabled={profileSaving}>
          {profileSaving ? "Zapisywanie..." : "Zapisz zmiany"}
        </button>
      </form>
    </section>

    <section class="account-card">
      <h2>Zmiana hasła</h2>
      {#if passwordError}<div class="form-error">{passwordError}</div>{/if}
      {#if passwordSuccess}
        <div class="form-success">Hasło zostało zmienione. Pozostałe urządzenia zostały wylogowane.</div>
      {/if}
      <form onsubmit={changePassword}>
        <div class="form-field">
          <label for="current-password">Obecne hasło</label>
          <input
            id="current-password"
            class="field-input"
            type="password"
            bind:value={currentPassword}
            required
            autocomplete="current-password"
          />
        </div>
        <div class="form-field">
          <label for="new-password">Nowe hasło</label>
          <input
            id="new-password"
            class="field-input"
            type="password"
            bind:value={newPassword}
            required
            minlength="8"
            maxlength="128"
            autocomplete="new-password"
          />
        </div>
        <div class="form-field">
          <label for="confirm-password">Powtórz nowe hasło</label>
          <input
            id="confirm-password"
            class="field-input"
            type="password"
            bind:value={confirmPassword}
            required
            minlength="8"
            maxlength="128"
            autocomplete="new-password"
          />
        </div>
        <button class="btn-primary" type="submit" disabled={passwordSaving}>
          {passwordSaving ? "Zapisywanie..." : "Zmień hasło"}
        </button>
      </form>
    </section>
  </div>
</div>

<style>
  .account-page {
    width: 100%;
    max-width: 960px;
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
    margin-bottom: 32px;
  }

  .page-header h1 {
    font-size: 34px;
    font-weight: 700;
    margin-bottom: 8px;
  }

  .page-header p {
    color: var(--text-500);
    font-size: 16px;
  }

  .account-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(300px, 1fr));
    gap: 24px;
    align-items: start;
  }

  .account-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 24px;
  }

  .account-card h2 {
    font-size: 18px;
    font-weight: 700;
    margin-bottom: 18px;
  }

  .form-field {
    text-align: left;
    margin-bottom: 18px;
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
    padding: 15px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    font-size: 16px;
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
    box-shadow: 0 0 0 1px var(--pink);
  }

  .field-hint {
    display: block;
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-300);
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    padding: 12px 30px;
    border-radius: 6px;
    font-size: 16px;
    cursor: pointer;
    transition: background-color 0.2s ease;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-primary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .form-error,
  .form-success {
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
    margin-bottom: 20px;
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
  }

  .form-success {
    background: var(--green-soft);
    color: var(--green-text);
    border: 1px solid var(--green-border);
  }

  @media (max-width: 640px) {
    .back-link {
      margin-bottom: 16px;
    }

    .page-header {
      margin-bottom: 20px;
    }

    .page-header h1 {
      font-size: 26px;
      line-height: 1.25;
    }

    .page-header p {
      font-size: 15px;
      overflow-wrap: anywhere;
    }

    .account-grid {
      grid-template-columns: minmax(0, 1fr);
      gap: 14px;
    }

    .account-card {
      padding: 18px 16px;
    }

    .field-input {
      padding: 13px 14px;
    }

    .btn-primary {
      width: 100%;
      padding: 14px 20px;
    }
  }
</style>
