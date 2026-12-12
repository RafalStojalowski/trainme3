<script>
  import { API_BASE } from "./api.js";
  import { hoursError, normalizeHours } from "./hours.js";
  import OpeningHoursEditor from "./OpeningHoursEditor.svelte";
  import ClosedDatesEditor from "./ClosedDatesEditor.svelte";
  import { guardUnsavedChanges } from "./leaveGuard.js";
  import SpecialistsCard from "./SpecialistsCard.svelte";

  let { onBack, onOpenLocation, onAddDoctor } = $props();

  let loading = $state(true);
  let loadError = $state("");
  let meta = $state(null); // { booking_unit, hours_label, venue_type }
  let form = $state(null);
  // Stan ostatnio wczytany lub zapisany - do wykrycia niezapisanych zmian.
  let savedForm = $state("");
  let doctorDirty = $state(false);
  let formDirty = $derived(!!form && JSON.stringify(form) !== savedForm);
  let dirty = $derived(formDirty || doctorDirty);

  $effect(() => guardUnsavedChanges(() => dirty));

  // Zamknięcie karty i odświeżenie strony: przeglądarka pokazuje wtedy własny komunikat.
  function warnBeforeUnload(event) {
    if (dirty) event.preventDefault();
  }

  let saving = $state(false);
  let formError = $state("");
  let savedFlash = $state(false);
  let savedFlashTimeout;

  function toForm(profile) {
    return {
      display_name: profile.display_name,
      phone: profile.phone ?? "",
      email: profile.email ?? "",
      website: profile.website,
      opening_hours: normalizeHours(profile.opening_hours),
      closed_dates: [...profile.closed_dates],
      general_info: profile.general_info,
      booking_minutes: profile.booking_minutes,
    };
  }

  function apply(data) {
    meta = { booking_unit: data.booking_unit, hours_label: data.hours_label, venue_type: data.venue_type };
    form = toForm(data.profile);
    savedForm = JSON.stringify(form);
  }

  async function load() {
    try {
      const res = await fetch(`${API_BASE}/api/business-profile`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      apply(await res.json());
      loadError = "";
    } catch {
      loadError = "Nie udało się wczytać głównych informacji. Spróbuj odświeżyć stronę.";
    } finally {
      loading = false;
    }
  }

  load();

  function validate() {
    if (form.phone.trim() && !/^\+[1-9]\d{6,14}$/.test(form.phone.trim())) {
      return "Telefon podaj w formacie międzynarodowym, np. +48221234567.";
    }
    if (form.website.trim() && !/^https?:\/\/\S+$/.test(form.website.trim())) {
      return "Adres strony musi zaczynać się od http:// lub https://.";
    }
    const minutes = Number(form.booking_minutes);
    if (!Number.isInteger(minutes) || minutes < 15 || minutes > 480) {
      return "Długość rezerwacji musi wynosić od 15 do 480 minut.";
    }
    return hoursError(form.opening_hours);
  }

  async function save() {
    formError = validate();
    if (formError) return;
    saving = true;
    savedFlash = false;
    clearTimeout(savedFlashTimeout);
    try {
      const res = await fetch(`${API_BASE}/api/business-profile`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          display_name: form.display_name.trim(),
          phone: form.phone.trim() || null,
          email: form.email.trim() || null,
          website: form.website.trim(),
          opening_hours: form.opening_hours,
          closed_dates: form.closed_dates,
          general_info: form.general_info.trim(),
          booking_minutes: Number(form.booking_minutes),
        }),
      });
      if (!res.ok) {
        formError =
          res.status === 422
            ? "Sprawdź pola formularza - któraś wartość ma niepoprawny format (np. adres e-mail)."
            : "Nie udało się zapisać zmian. Spróbuj ponownie.";
        return;
      }
      apply(await res.json());
      savedFlash = true;
      savedFlashTimeout = setTimeout(() => (savedFlash = false), 3000);
    } catch {
      formError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }
</script>

<svelte:window onbeforeunload={warnBeforeUnload} />

<div class="info-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <h1>Główne <span class="highlight">informacje</span></h1>
    <p>
      Dane wspólne dla wszystkich Twoich lokali. Asystent zna je w każdej rozmowie. Szczegóły pojedynczego lokalu
      (np. inne godziny) ustawisz na stronie lokalu.
    </p>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <div class="form-error">{loadError}</div>
  {:else}
    <!-- Poza formularzem: specjaliści mają własny zapis. -->
    {#if meta.venue_type === "clinic" && onOpenLocation}
      <SpecialistsCard {onOpenLocation} {onAddDoctor} bind:dirty={doctorDirty} />
    {/if}
    <form class="info-form" onsubmit={(event) => { event.preventDefault(); save(); }}>
      <section class="card">
        <h2>Firma i kontakt</h2>
        <div class="grid">
          <label class="field">
            <span>Nazwa widoczna dla gości</span>
            <input type="text" maxlength="120" bind:value={form.display_name} placeholder="np. Apartamenty Stare Miasto" />
          </label>
          <label class="field">
            <span>Telefon</span>
            <input type="tel" maxlength="16" bind:value={form.phone} placeholder="+48221234567" />
          </label>
          <label class="field">
            <span>E-mail</span>
            <input type="email" maxlength="254" bind:value={form.email} placeholder="kontakt@twojafirma.pl" />
          </label>
          <label class="field">
            <span>Strona internetowa</span>
            <input type="url" maxlength="200" bind:value={form.website} placeholder="https://twojafirma.pl" />
          </label>
        </div>
      </section>

      <section class="card">
        <h2>{meta.hours_label}</h2>
        <p class="muted small">Domyślne dla wszystkich lokali - każdy lokal może mieć własne.</p>
        <OpeningHoursEditor bind:hours={form.opening_hours} />
        {#if meta.booking_unit === "slot"}
          <label class="field narrow">
            <span>Domyślna długość rezerwacji (minuty)</span>
            <input type="number" min="15" max="480" step="15" bind:value={form.booking_minutes} />
          </label>
        {/if}
      </section>

      <section class="card">
        <h2>Dni zamknięte</h2>
        <p class="muted small">Święta i inne dni, w które wszystkie lokale są nieczynne.</p>
        <ClosedDatesEditor bind:dates={form.closed_dates} />
      </section>

      <section class="card">
        <h2>Informacje ogólne</h2>
        <p class="muted small">Np. formy płatności, parking, zwierzęta, zasady anulowania. Asystent przekaże je gościom.</p>
        <textarea rows="6" maxlength="3000" bind:value={form.general_info}></textarea>
        <span class="counter">{form.general_info.length} / 3000</span>
      </section>

      {#if formError}<div class="form-error">{formError}</div>{/if}
      <div class="actions">
        <button type="submit" class="btn-primary" disabled={saving}>{saving ? "Zapisywanie..." : "Zapisz"}</button>
        {#if savedFlash}<span class="saved"><i class="fa-solid fa-circle-check"></i> Zapisano.</span>{/if}
        {#if formDirty && !saving}<span class="muted small">Masz niezapisane zmiany.</span>{/if}
      </div>
    </form>
  {/if}
</div>

<style>
  .info-page {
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
    margin-bottom: 12px;
  }

  .info-form {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
  }

  .card h2 {
    font-size: 17px;
    font-weight: 700;
    margin-bottom: 6px;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 14px 18px;
    margin-top: 12px;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 5px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
  }

  .field.narrow {
    max-width: 280px;
    margin-top: 14px;
  }

  .field input,
  textarea {
    padding: 9px 12px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
    font-weight: 400;
  }

  textarea {
    width: 100%;
    resize: vertical;
  }

  .field input:focus,
  textarea:focus {
    outline: none;
    border-color: var(--pink);
  }

  .counter {
    display: block;
    text-align: right;
    font-size: 12px;
    color: var(--text-500);
    margin-top: 4px;
  }

  .actions {
    display: flex;
    align-items: center;
    gap: 14px;
    padding-bottom: 32px;
  }

  .saved {
    font-size: 14px;
    color: var(--text-800);
  }

  .saved i {
    color: var(--pink);
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 10px 26px;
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

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
  }

  @media (max-width: 640px) {
    .page-header h1 {
      font-size: 26px;
      line-height: 1.25;
    }

    .card {
      padding: 16px;
    }

    .grid {
      grid-template-columns: minmax(0, 1fr);
    }

    .btn-primary {
      flex: 1;
      padding: 13px 16px;
    }
  }
</style>
