<script>
  import { slide } from "svelte/transition";
  import { API_BASE } from "./api.js";
  import OwnerOnly from "./OwnerOnly.svelte";
  import { emptyHours, hoursError, hoursSummary, normalizeHours } from "./hours.js";
  import OpeningHoursEditor from "./OpeningHoursEditor.svelte";
  import ClosedDatesEditor from "./ClosedDatesEditor.svelte";
  import OfferingsEditor from "./OfferingsEditor.svelte";
  import { DEFAULT_VENUE } from "./venue.js";

  let { locationId, onOpenBusinessInfo, venue = DEFAULT_VENUE, resources = [] } = $props();

  let loading = $state(true);
  let loadError = $state("");
  let data = $state(null);
  let form = $state(null);
  let editing = $state(false);
  let saving = $state(false);
  let formError = $state("");

  function toForm(details, defaults) {
    return {
      phone: details.phone ?? "",
      own_hours: details.opening_hours !== null,
      // Przy przełączeniu na własne godziny startujemy od domyślnych - łatwiej poprawić niż wpisywać od zera.
      opening_hours: normalizeHours(details.opening_hours ?? defaults ?? emptyHours()),
      closed_dates: [...details.closed_dates],
      extra_info: details.extra_info,
      own_minutes: details.booking_minutes !== null,
      booking_minutes: details.booking_minutes ?? 120,
    };
  }

  async function load(id) {
    loading = true;
    try {
      const res = await fetch(`${API_BASE}/api/locations/${id}/details`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      data = await res.json();
      form = toForm(data.details, data.default_opening_hours);
      loadError = "";
    } catch {
      loadError = "Nie udało się wczytać szczegółów lokalu.";
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    editing = false;
    load(locationId);
  });

  let details = $derived(data?.details);
  let effectiveHours = $derived(details ? (details.opening_hours ?? data.default_opening_hours) : null);

  function startEdit() {
    form = toForm(data.details, data.default_opening_hours);
    formError = "";
    editing = true;
  }

  function validate() {
    if (form.phone.trim() && !/^\+[1-9]\d{6,14}$/.test(form.phone.trim())) {
      return "Telefon podaj w formacie międzynarodowym, np. +48221234567.";
    }
    if (form.own_minutes) {
      const minutes = Number(form.booking_minutes);
      if (!Number.isInteger(minutes) || minutes < 15 || minutes > 480) return "Długość rezerwacji: od 15 do 480 minut.";
    }
    return form.own_hours ? hoursError(form.opening_hours) : "";
  }

  async function save() {
    formError = validate();
    if (formError) return;
    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/locations/${locationId}/details`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          phone: form.phone.trim() || null,
          opening_hours: form.own_hours ? form.opening_hours : null,
          closed_dates: form.closed_dates,
          extra_info: form.extra_info.trim(),
          booking_minutes: data.booking_unit === "slot" && form.own_minutes ? Number(form.booking_minutes) : null,
        }),
      });
      if (!res.ok) {
        formError = res.status === 422 ? "Sprawdź pola formularza." : "Nie udało się zapisać zmian. Spróbuj ponownie.";
        return;
      }
      data = await res.json();
      editing = false;
    } catch {
      formError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }
</script>

<div class="details-card">
  <div class="card-head">
    <h3>Szczegóły lokalu</h3>
    {#if data && !editing}
      <OwnerOnly>
        <button type="button" class="btn-secondary" onclick={startEdit}><i class="fa-solid fa-pen"></i> Edytuj</button>
      </OwnerOnly>
    {/if}
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <p class="form-error">{loadError}</p>
  {:else if !editing}
    <dl class="summary">
      <dt>{data.hours_label}</dt>
      <dd>
        {#if details.opening_hours === null}
          <span class="muted small">
            Jak w {#if onOpenBusinessInfo}<button type="button" class="link-btn" onclick={onOpenBusinessInfo}>głównych informacjach</button>{:else}głównych informacjach{/if}
          </span>
        {/if}
        <ul class="hours-list">
          {#each hoursSummary(effectiveHours) as day (day.key)}
            <li><span>{day.label}</span><span class:muted={day.value === "nieczynne"}>{day.value}</span></li>
          {/each}
        </ul>
      </dd>
      {#if details.phone}
        <dt>Telefon lokalu</dt>
        <dd>{details.phone}</dd>
      {/if}
      {#if details.closed_dates.length}
        <dt>Dodatkowe dni zamknięte</dt>
        <dd>{details.closed_dates.length}</dd>
      {/if}
      {#if data.booking_unit === "slot"}
        <dt>Długość rezerwacji</dt>
        <dd>{details.booking_minutes ?? data.default_booking_minutes} min</dd>
      {/if}
      {#if details.extra_info}
        <dt>Informacje o lokalu</dt>
        <dd class="pre">{details.extra_info}</dd>
      {/if}
    </dl>
  {:else}
    <form class="editor" transition:slide={{ duration: 180 }} onsubmit={(event) => { event.preventDefault(); save(); }}>
      <label class="field">
        <span>Telefon lokalu (opcjonalnie)</span>
        <input type="tel" maxlength="16" bind:value={form.phone} placeholder="+48221234567" />
      </label>

      <div class="field">
        <span>{data.hours_label}</span>
        <label class="check">
          <input type="checkbox" bind:checked={form.own_hours} />
          Ten lokal ma inne godziny niż w głównych informacjach
        </label>
        {#if form.own_hours}
          <OpeningHoursEditor bind:hours={form.opening_hours} />
        {/if}
      </div>

      {#if data.booking_unit === "slot"}
        <div class="field">
          <label class="check">
            <input type="checkbox" bind:checked={form.own_minutes} />
            Inna długość rezerwacji niż domyślne {data.default_booking_minutes} min
          </label>
          {#if form.own_minutes}
            <input class="narrow" type="number" min="15" max="480" step="15" bind:value={form.booking_minutes} />
          {/if}
        </div>
      {/if}

      <div class="field">
        <span>Dodatkowe dni zamknięte tego lokalu</span>
        <ClosedDatesEditor bind:dates={form.closed_dates} />
      </div>

      <label class="field">
        <span>Informacje o lokalu dla asystenta</span>
        <textarea rows="4" maxlength="3000" bind:value={form.extra_info} placeholder="np. dojazd, parking, kod do furtki wydawany po potwierdzeniu"></textarea>
      </label>

      {#if formError}<p class="form-error">{formError}</p>{/if}
      <div class="actions">
        <button type="submit" class="btn-primary" disabled={saving}>{saving ? "Zapisywanie..." : "Zapisz"}</button>
        <button type="button" class="btn-secondary" onclick={() => (editing = false)} disabled={saving}>Anuluj</button>
      </div>
    </form>
  {/if}

  {#if venue.uses_services && !loading && !loadError}
    <OfferingsEditor {locationId} {resources} {venue} />
  {/if}
</div>

<style>
  .details-card {
    flex-shrink: 0;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
  }

  .card-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 12px;
  }

  .card-head h3 {
    font-size: 17px;
    font-weight: 700;
  }

  .summary {
    display: grid;
    grid-template-columns: 170px minmax(0, 1fr);
    gap: 10px 16px;
    font-size: 14px;
  }

  .summary dt {
    color: var(--text-500);
    font-weight: 600;
  }

  .summary dd {
    margin: 0;
  }

  .hours-list {
    list-style: none;
    padding: 0;
    margin: 4px 0 0;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .hours-list li {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    max-width: 320px;
  }

  .pre {
    white-space: pre-line;
  }

  .editor {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
  }

  .check {
    display: flex;
    align-items: center;
    gap: 8px;
    font-weight: 400;
    font-size: 14px;
    cursor: pointer;
  }

  .check input {
    accent-color: var(--pink);
  }

  .field input[type="tel"],
  .field input[type="number"],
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

  .narrow {
    max-width: 160px;
  }

  textarea {
    resize: vertical;
  }

  .actions {
    display: flex;
    gap: 10px;
  }

  .muted {
    color: var(--text-500);
  }

  .small {
    font-size: 13px;
  }

  .link-btn {
    background: none;
    border: none;
    padding: 0;
    color: var(--pink);
    font-family: inherit;
    font-size: inherit;
    cursor: pointer;
    text-decoration: underline;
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
    padding: 8px 14px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
  }

  .btn-secondary:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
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
    .details-card {
      padding: 16px;
    }

    .summary {
      grid-template-columns: minmax(0, 1fr);
      gap: 4px;
    }

    .summary dd {
      margin-bottom: 8px;
    }
  }
</style>
