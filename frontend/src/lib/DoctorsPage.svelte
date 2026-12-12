<script>
  import { tick } from "svelte";
  import { slide } from "svelte/transition";
  import { API_BASE } from "./api.js";
  import { capitalizeName } from "./format.js";
  import { generatePassword, passwordRules } from "./password.js";
  import DoctorPlacements from "./DoctorPlacements.svelte";
  import PasswordRules from "./PasswordRules.svelte";
  import SpecialistEditor from "./SpecialistEditor.svelte";

  // Lekarz to jedna osoba: lokalizacje i godziny pracy (specialist) oraz konto do logowania (account).
  // startAdding: wejście z przycisku „Dodaj lekarza” na stronie lokalizacji (presetLocationId - od razu zaznaczona).
  let { onBack, onOpenLocation, startAdding = false, presetLocationId = null } = $props();

  let doctors = $state([]); // [{ specialist, account }] - jedno z pól może być puste
  let locations = $state([]);
  let loading = $state(true);
  let loadError = $state("");

  async function getJson(path) {
    const res = await fetch(`${API_BASE}${path}`, { credentials: "include" });
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }

  async function load() {
    try {
      [doctors, locations] = await Promise.all([getJson("/api/doctors"), getJson("/api/locations")]);
      loadError = "";
    } catch {
      loadError = "Nie udało się pobrać listy lekarzy. Odśwież stronę.";
    } finally {
      loading = false;
    }
  }

  async function start() {
    await load();
    if (!startAdding) return;
    if (locations.length) show("new");
    // Odświeżenie strony nie ma otwierać formularza jeszcze raz.
    window.history.replaceState({}, "", window.location.pathname);
  }

  start();

  const keyOf = (doctor) => (doctor.specialist ? `s${doctor.specialist.id}` : `a${doctor.account.id}`);
  const nameOf = (doctor) =>
    doctor.specialist?.name ?? (capitalizeName(doctor.account.full_name) || doctor.account.email);

  let withoutAccount = $derived(doctors.filter((doctor) => doctor.specialist && !doctor.account));

  // Jeden formularz naraz. mode: "new" | "edit" | "account" | "password" | "delete" | "link"
  let open = $state(null); // { mode, key }
  let form = $state({ full_name: "", email: "", password: "" });
  let linkTarget = $state("");
  let error = $state("");
  let success = $state("");
  let passwordVisible = $state(false);
  // Dane do przekazania lekarzowi po założeniu konta lub zmianie hasła - tylko w pamięci strony.
  let credentials = $state(null); // { email, password }
  let copyState = $state(""); // "" | "copied" | "error"
  let busy = $state(false);

  let rules = $derived(passwordRules(form.password, { email: form.email, fullName: form.full_name }));
  let passwordStrong = $derived(rules.every((rule) => rule.ok));

  function show(mode, doctor = null) {
    open = { mode, key: doctor ? keyOf(doctor) : null };
    form = {
      // Tytuł zostaje przy lekarzu - na koncie jest samo imię i nazwisko, bo nim witamy po zalogowaniu.
      full_name: doctor?.account?.full_name ?? doctor?.specialist?.name.replace(/^((prof|dr|hab|lek|med|n|mgr)\b\.?\s*)+/i, "") ?? "",
      email: doctor?.account?.email ?? "",
      password: "",
    };
    linkTarget = "";
    error = "";
    success = "";
    credentials = null;
    passwordVisible = false;
  }

  function fillPassword() {
    form.password = generatePassword({ email: form.email, fullName: form.full_name });
    passwordVisible = true;
    error = "";
  }

  async function copyCredentials() {
    try {
      await navigator.clipboard.writeText(`Adres: ${window.location.origin}\nE-mail: ${credentials.email}\nHasło: ${credentials.password}`);
      copyState = "copied";
    } catch {
      copyState = "error";
    }
  }

  // Formularz otwarty poza ekranem (np. konto świeżo dodanego lekarza) ma być od razu widoczny.
  function revealForm(node) {
    node.scrollIntoView({ block: "center" });
    node.querySelector("input[type=email]")?.focus({ preventScroll: true });
  }

  function close() {
    open = null;
    error = "";
    form = { full_name: "", email: "", password: "" };
  }

  const isOpen = (mode, doctor) => open?.mode === mode && open.key === keyOf(doctor);

  async function send(path, method, body, messages = {}) {
    busy = true;
    error = "";
    try {
      const res = await fetch(`${API_BASE}/api/doctors${path}`, {
        method,
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: body ? JSON.stringify(body) : undefined,
      });
      if (res.ok) return true;
      error = messages[res.status] ?? "Nie udało się zapisać zmian. Spróbuj ponownie.";
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      busy = false;
    }
    return false;
  }

  async function finish(message, newCredentials = null) {
    close();
    success = message;
    credentials = newCredentials;
    copyState = "";
    await load();
    // Komunikat jest nad listą, a formularz mógł być na jej końcu.
    await tick();
    window.scrollTo({ top: 0 });
  }

  async function specialistSaved(saved) {
    const isNew = open?.mode === "new";
    close();
    await load();
    const doctor = doctors.find((item) => item.specialist?.id === saved.id);
    // Nowemu lekarzowi od razu proponujemy konto - ten krok można pominąć.
    if (isNew && doctor) show("account", doctor);
    success = isNew ? `${saved.name} - dodano do lokalizacji. Teraz możesz założyć konto do logowania.` : "Zapisano zmiany.";
  }

  function checkPassword() {
    if (!passwordStrong) error = "Hasło nie spełnia wszystkich wymagań.";
    return passwordStrong;
  }

  async function createAccount(event, doctor) {
    event.preventDefault();
    if (!checkPassword()) return;
    const body = {
      full_name: form.full_name.trim(),
      email: form.email.trim(),
      password: form.password,
      specialist_id: doctor.specialist.id,
    };
    const ok = await send("", "POST", body, {
      409: "Nie można założyć konta: ten adres e-mail jest już zajęty, lekarz ma już konto albo osiągnięto limit 50 kont.",
      422: "Sprawdź imię i nazwisko oraz adres e-mail.",
    });
    if (ok) {
      await finish("Konto jest gotowe. Przekaż lekarzowi dane do logowania:", { email: body.email, password: body.password });
    }
  }

  async function resetPassword(event, doctor) {
    event.preventDefault();
    if (!checkPassword()) return;
    const { email } = doctor.account;
    const { password } = form;
    if (await send(`/${doctor.account.id}/password`, "PUT", { password })) {
      await finish(`Hasło zmienione. ${nameOf(doctor)} musi zalogować się ponownie, nowe dane:`, { email, password });
    }
  }

  async function removeAccount(doctor) {
    if (await send(`/${doctor.account.id}`, "DELETE")) {
      await finish(`Konto ${doctor.account.email} zostało usunięte.`);
    }
  }

  async function linkAccount(event, doctor) {
    event.preventDefault();
    const ok = await send(`/${doctor.account.id}/specialist`, "PUT", { specialist_id: Number(linkTarget) }, {
      409: "Ten lekarz ma już konto. Odśwież stronę.",
    });
    if (ok) await finish("Konto zostało połączone z lekarzem.");
  }
</script>

{#snippet passwordField(label)}
  <div>
    <label for="doctor-password">{label}</label>
    <div class="password-row">
      <input
        id="doctor-password"
        class="field-input"
        type={passwordVisible ? "text" : "password"}
        maxlength="128"
        required
        autocomplete="new-password"
        aria-describedby="doctor-password-rules"
        bind:value={form.password}
      />
      <button type="button" class="btn-secondary" onclick={fillPassword}><i class="fa-solid fa-wand-magic-sparkles"></i> Wygeneruj</button>
      <button
        type="button"
        class="btn-secondary"
        onclick={() => (passwordVisible = !passwordVisible)}
        aria-label={passwordVisible ? "Ukryj hasło" : "Pokaż hasło"}
      >
        <i class="fa-solid {passwordVisible ? 'fa-eye-slash' : 'fa-eye'}"></i>
      </button>
    </div>
    <PasswordRules id="doctor-password-rules" {rules} />
  </div>
{/snippet}

{#snippet formFooter(label, disabled = false)}
  {#if error}<div class="form-error" role="alert">{error}</div>{/if}
  <div class="form-actions">
    <button type="submit" class="btn-primary" disabled={busy || disabled}>{busy ? "Zapisywanie..." : label}</button>
    <button type="button" class="btn-secondary" disabled={busy} onclick={close}>Anuluj</button>
  </div>
{/snippet}

<div class="doctors-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <h1>Lekarze <span class="highlight">gabinetu</span></h1>
    <p>
      Gdzie i kiedy przyjmuje każdy lekarz oraz kto może się logować. Lekarz z kontem widzi wszystkie wizyty, rozmowy
      i karty pacjentów gabinetu, ale niczego nie może zmienić.
    </p>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <div class="form-error" role="alert">{loadError}</div>
  {:else}
    {#if success}
      <div class="form-success" role="status">
        {success}
        {#if credentials}
          <div class="credentials">
            <span>E-mail: <strong>{credentials.email}</strong></span>
            <span>Hasło: <strong>{credentials.password}</strong></span>
            <button type="button" class="btn-secondary" onclick={copyCredentials}>
              <i class="fa-solid {copyState === 'copied' ? 'fa-check' : 'fa-copy'}"></i>
              {copyState === "copied" ? "Skopiowano" : "Kopiuj dane"}
            </button>
            {#if copyState === "error"}<span>Nie udało się skopiować - zaznacz i skopiuj ręcznie.</span>{/if}
          </div>
          <p class="muted small">Hasła nie da się później odczytać - po wyjściu z tej strony można je tylko zmienić.</p>
        {/if}
      </div>
    {/if}

    <div class="doctor-list">
      {#if open?.mode === "new"}
        <article class="doctor-card editing">
          <h2 class="new-title">Nowy lekarz</h2>
          <SpecialistEditor {locations} {presetLocationId} onSaved={specialistSaved} onCancel={close} />
        </article>
      {:else if locations.length}
        <div>
          <button type="button" class="btn-primary" onclick={() => show("new")}>
            <i class="fa-solid fa-plus"></i> Dodaj lekarza
          </button>
        </div>
      {:else}
        <p class="muted">Najpierw dodaj lokalizację na stronie Lokalizacje - lekarza przypisuje się do lokalizacji.</p>
      {/if}

      {#each doctors as doctor (keyOf(doctor))}
        <article class="doctor-card" class:editing={open?.key === keyOf(doctor)}>
          {#if isOpen("edit", doctor)}
            <SpecialistEditor specialist={doctor.specialist} {locations} onSaved={specialistSaved} onCancel={close} />
          {:else}
            <div class="doctor-top">
              <div>
                <h2>{nameOf(doctor)}</h2>
                {#if doctor.specialist?.description}<span class="muted small">{doctor.specialist.description}</span>{/if}
              </div>
              {#if doctor.specialist && open === null}
                <button type="button" class="btn-secondary" onclick={() => show("edit", doctor)} aria-label={`Edytuj: ${nameOf(doctor)}`}>
                  <i class="fa-solid fa-pen"></i> Lokalizacje i godziny
                </button>
              {/if}
            </div>

            {#if doctor.specialist}
              <DoctorPlacements placements={doctor.specialist.placements} {onOpenLocation} />
            {:else}
              <p class="unlinked">
                <i class="fa-solid fa-triangle-exclamation" aria-hidden="true"></i>
                Konto nie jest połączone z lekarzem, więc nie ma lokalizacji ani godzin pracy.
              </p>
            {/if}

            <div class="account">
              {#if doctor.account}
                <span class="account-info">
                  <i class="fa-solid fa-user-check" aria-hidden="true"></i> Konto: {doctor.account.email}
                </span>
              {:else}
                <button
                  type="button"
                  class="no-account"
                  disabled={busy || open?.mode === "new" || open?.mode === "edit" || isOpen("account", doctor)}
                  onclick={() => show("account", doctor)}
                >
                  <i class="fa-solid fa-user-plus" aria-hidden="true"></i>
                  <span>Brak konta - <strong>załóż konto</strong></span>
                </button>
              {/if}
              {#if open === null && doctor.account}
                <div class="doctor-actions">
                    {#if !doctor.specialist && withoutAccount.length}
                      <button type="button" class="btn-secondary" onclick={() => show("link", doctor)}>
                        <i class="fa-solid fa-link"></i> Połącz z lekarzem
                      </button>
                    {/if}
                    <button type="button" class="btn-secondary" onclick={() => show("password", doctor)}>
                      <i class="fa-solid fa-key"></i> Zmień hasło
                    </button>
                    <button type="button" class="btn-secondary" onclick={() => show("delete", doctor)}>
                      <i class="fa-solid fa-trash"></i> Usuń konto
                    </button>
                </div>
              {/if}
            </div>

            {#if isOpen("account", doctor)}
              <form class="editor" transition:slide={{ duration: 200 }} use:revealForm onsubmit={(event) => createAccount(event, doctor)}>
                <div>
                  <label for="doctor-name">Imię i nazwisko na koncie</label>
                  <input id="doctor-name" class="field-input" type="text" maxlength="255" required autocomplete="off" bind:value={form.full_name} />
                </div>
                <div>
                  <label for="doctor-email">Adres e-mail</label>
                  <input id="doctor-email" class="field-input" type="email" maxlength="255" required autocomplete="off" bind:value={form.email} />
                </div>
                {@render passwordField("Hasło")}
                {@render formFooter("Utwórz konto")}
              </form>
            {:else if isOpen("password", doctor)}
              <form class="editor" transition:slide={{ duration: 200 }} onsubmit={(event) => resetPassword(event, doctor)}>
                {@render passwordField("Nowe hasło")}
                {@render formFooter("Zmień hasło")}
              </form>
            {:else if isOpen("link", doctor)}
              <form class="editor" transition:slide={{ duration: 200 }} onsubmit={(event) => linkAccount(event, doctor)}>
                <div>
                  <label for="doctor-link">Lekarz, do którego należy to konto</label>
                  <select id="doctor-link" class="field-input" required bind:value={linkTarget}>
                    <option value="" disabled>Wybierz lekarza</option>
                    {#each withoutAccount as option (option.specialist.id)}
                      <option value={String(option.specialist.id)}>
                        {option.specialist.name} ({option.specialist.placements.map((p) => p.location_name).join(", ")})
                      </option>
                    {/each}
                  </select>
                </div>
                {@render formFooter("Połącz", !linkTarget)}
              </form>
            {:else if isOpen("delete", doctor)}
              <form class="editor" transition:slide={{ duration: 200 }} onsubmit={(event) => { event.preventDefault(); removeAccount(doctor); }}>
                <p>
                  Usunąć konto {doctor.account.email}? Lekarz od razu straci możliwość logowania. Jego lokalizacje, godziny
                  pracy i wizyty zostaną bez zmian.
                </p>
                {@render formFooter("Usuń konto")}
              </form>
            {/if}
          {/if}
        </article>
      {:else}
        {#if open === null}
          <div class="empty-state">
            <i class="fa-solid fa-user-doctor"></i>
            <p>Nie ma jeszcze żadnego lekarza.</p>
          </div>
        {/if}
      {/each}
    </div>
  {/if}
</div>

<style>
  .doctors-page {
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

  .small {
    font-size: 13px;
  }

  .doctor-list {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .doctor-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
    transition: border-color 0.2s ease;
  }

  .doctor-card.editing {
    border-color: var(--pink);
  }

  .doctor-top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }

  .doctor-top h2 {
    font-size: 17px;
    font-weight: 700;
  }

  .editor {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-top: 16px;
    padding-top: 16px;
    border-top: 1px solid var(--border-soft);
  }

  .new-title {
    margin-bottom: 16px;
    font-size: 17px;
    font-weight: 700;
  }

  .unlinked {
    margin-top: 10px;
    color: var(--amber-strong);
    font-size: 13px;
  }

  .account {
    display: flex;
    align-items: center;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 10px 16px;
    margin-top: 16px;
    padding-top: 14px;
    border-top: 1px solid var(--border-soft);
  }

  .no-account {
    display: inline-flex;
    align-items: center;
    gap: 9px;
    padding: 9px 16px;
    border: 1px dashed var(--pink);
    border-radius: 999px;
    background: var(--pink-soft);
    color: var(--pink-text);
    font-family: inherit;
    font-size: 14px;
    cursor: pointer;
  }

  .no-account strong {
    text-decoration: underline;
  }

  .no-account:disabled {
    opacity: 0.6;
    cursor: default;
  }

  .password-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .password-row .field-input {
    flex: 1 1 220px;
  }

  .credentials {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 8px 20px;
    margin: 8px 0;
    overflow-wrap: anywhere;
  }

  .account-info {
    min-width: 0;
    overflow-wrap: anywhere;
    font-size: 14px;
  }

  .account-info i {
    width: 20px;
    color: var(--text-500);
  }

  .doctor-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
  }

  .editor label {
    display: block;
    margin-bottom: 6px;
    font-size: 14px;
    font-weight: 600;
  }

  .field-input {
    width: 100%;
    max-width: 420px;
    padding: 11px 14px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 15px;
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
  }

  .form-success {
    margin-bottom: 16px;
    padding: 10px 14px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface-2);
    font-size: 14px;
  }

  .form-actions {
    display: flex;
    gap: 10px;
    margin-top: 6px;
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 10px 22px;
    font-size: 14px;
    font-family: inherit;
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

  .btn-secondary {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 10px 18px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
  }

  .btn-secondary:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    padding: 56px 20px;
    text-align: center;
    background: var(--surface);
    border: 1px dashed var(--border-gray);
    border-radius: 12px;
    color: var(--text-500);
  }

  .empty-state i {
    font-size: 28px;
    color: var(--text-100);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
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
    }

    .doctor-list {
      gap: 12px;
    }

    .doctor-card {
      padding: 16px;
    }

    .doctor-top {
      gap: 12px;
    }

    .doctor-top > div {
      min-width: 0;
      overflow-wrap: anywhere;
    }

    .doctor-top .btn-secondary {
      width: 100%;
      justify-content: center;
      padding: 12px 18px;
    }

    .form-actions > * {
      flex: 1;
      justify-content: center;
      padding: 13px 16px;
    }
  }
</style>
