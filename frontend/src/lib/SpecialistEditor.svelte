<script>
  import { API_BASE } from "./api.js";
  import { emptyHours, hoursConflict, hoursError, normalizeHours } from "./hours.js";
  import OpeningHoursEditor from "./OpeningHoursEditor.svelte";

  // Formularz specjalisty: dane osoby, lokalizacje i godziny pracy w każdej z nich.
  // specialist = null oznacza nową osobę. Komponent bywa osadzany na różnych stronach, dlatego nie jest elementem <form>.
  let { specialist = null, locations, presetLocationId = null, onSaved, onCancel, dirty = $bindable(false) } = $props();

  const uid = $props.id();

  // Formularz startuje z danych z chwili otwarcia - rodzic montuje go od nowa dla każdej osoby.
  function initialForm() {
    return {
      name: specialist?.name ?? "",
      description: specialist?.description ?? "",
      places: locations.map((location) => {
        const placement = specialist?.placements.find((p) => p.location_id === location.id);
        return {
          id: location.id,
          name: location.name,
          selected: placement ? true : !specialist && (location.id === presetLocationId || locations.length === 1),
          inactive: placement ? !placement.is_active : false,
          own_hours: !!placement?.working_hours,
          hours: placement?.working_hours ? normalizeHours(placement.working_hours) : emptyHours(),
        };
      }),
    };
  }

  let form = $state(initialForm());
  const initial = JSON.stringify(initialForm());

  $effect(() => {
    dirty = JSON.stringify(form) !== initial;
    return () => (dirty = false);
  });

  let saving = $state(false);
  let error = $state("");

  let selected = $derived(form.places.filter((place) => place.selected));
  // Wyłączone przypisanie nie zajmuje czasu osoby, więc nie liczy się do nakładania godzin.
  let working = $derived(selected.filter((place) => !place.inactive));
  let severalPlaces = $derived(working.length > 1);

  function usesOwnHours(place) {
    return place.own_hours || (severalPlaces && !place.inactive);
  }

  let conflict = $derived(severalPlaces ? hoursConflict(working) : "");

  function validate() {
    if (!form.name.trim()) return "Podaj imię i nazwisko lekarza.";
    if (!selected.length) return "Wybierz przynajmniej jedną lokalizację.";
    for (const place of selected.filter(usesOwnHours)) {
      const message = hoursError(place.hours);
      if (message) return `${place.name} - ${message}`;
      if (!Object.values(place.hours).some((ranges) => ranges.length)) {
        return `Podaj godziny pracy w lokalizacji „${place.name}”.`;
      }
    }
    return conflict;
  }

  async function save() {
    error = validate();
    if (error) return;
    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/specialists${specialist ? `/${specialist.id}` : ""}`, {
        method: specialist ? "PUT" : "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: form.name.trim(),
          description: form.description.trim(),
          placements: selected.map((place) => ({
            location_id: place.id,
            working_hours: usesOwnHours(place) ? place.hours : null,
          })),
        }),
      });
      if (!res.ok) {
        // 409: kolizja godzin lub wizyt - komunikat z backendu jest po polsku i gotowy do pokazania.
        const body = res.status === 409 ? await res.json().catch(() => ({})) : {};
        error = typeof body.detail === "string" ? body.detail : "Nie udało się zapisać. Sprawdź pola formularza.";
        return;
      }
      onSaved(await res.json());
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }
</script>

<div class="editor">
  <label class="field">
    <span>Imię i nazwisko</span>
    <input type="text" maxlength="255" bind:value={form.name} placeholder="np. dr Anna Nowak" />
  </label>
  <label class="field">
    <span>Specjalizacja / opis</span>
    <input type="text" maxlength="500" bind:value={form.description} placeholder="np. internista" />
  </label>

  <div class="places" role="group" aria-labelledby={`${uid}-places`}>
    <span class="label" id={`${uid}-places`}>Gdzie przyjmuje</span>
    {#if severalPlaces}
      <p class="hint">Godziny pracy w różnych lokalizacjach nie mogą się nakładać.</p>
    {/if}
    {#each form.places as place (place.id)}
      <div class="place" class:selected={place.selected}>
        <label class="check">
          <input type="checkbox" bind:checked={place.selected} />
          <span>{place.name}{place.inactive ? " (wyłączony w tej lokalizacji)" : ""}</span>
        </label>
        {#if place.selected}
          {#if !severalPlaces || place.inactive}
            <label class="check small">
              <input type="checkbox" bind:checked={place.own_hours} />
              <span>Własne godziny pracy (bez zaznaczenia: jak w lokalizacji)</span>
            </label>
          {/if}
          {#if usesOwnHours(place)}
            <OpeningHoursEditor bind:hours={place.hours} />
          {/if}
        {/if}
      </div>
    {/each}
    {#if selected.some(usesOwnHours)}
      <p class="hint">Asystent umawia wizyty w godzinach pracy lekarza, ale tylko gdy lokalizacja jest otwarta.</p>
    {/if}
  </div>

  {#if error || conflict}<p class="error" role="alert">{conflict || error}</p>{/if}
  <div class="actions">
    <button type="button" class="btn-primary" onclick={save} disabled={saving}>{saving ? "Zapisywanie..." : "Zapisz"}</button>
    <button type="button" class="btn-secondary" onclick={onCancel} disabled={saving}>Anuluj</button>
  </div>
</div>

<style>
  .editor {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 5px;
  }

  .field span,
  .label {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
  }

  .field input {
    padding: 9px 12px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .field input:focus {
    outline: none;
    border-color: var(--pink);
  }

  .places {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .place {
    display: flex;
    flex-direction: column;
    gap: 10px;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 11px 14px;
  }

  .place.selected {
    border-color: var(--pink-border);
  }

  .check {
    display: flex;
    align-items: center;
    gap: 9px;
    font-size: 14px;
    font-weight: 600;
    color: var(--text-800);
    cursor: pointer;
  }

  .check.small {
    font-size: 13px;
    font-weight: 400;
  }

  .check input {
    accent-color: var(--pink);
    flex-shrink: 0;
  }

  .hint {
    font-size: 13px;
    color: var(--text-500);
  }

  .error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
  }

  .actions {
    display: flex;
    gap: 10px;
  }

  .btn-primary,
  .btn-secondary {
    border-radius: 6px;
    padding: 10px 22px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: 1px solid transparent;
  }

  .btn-secondary {
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
  }

  button:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }
</style>
