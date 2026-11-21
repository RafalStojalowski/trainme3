<script>
  import { API_BASE } from "./api.js";
  import { capitalize, timeOf } from "./venue.js";

  // Pola terminu rezerwacji - zależne od typu lokali (noce albo godzina + osoby / usługa).
  // form edytowany w miejscu (bind:form), resources = lista z GET /api/resources.
  let { form = $bindable(), resources, venue, offeringsByLocation = {}, idPrefix = "booking" } = $props();

  let resource = $derived(resources.find((r) => r.id === Number(form.resource_id)));
  let offerings = $derived(resource ? (offeringsByLocation[resource.location_id] ?? []) : []);
  // Usługa może mieć przypisane konkretne osoby - pokazujemy, kto ją wykonuje.
  let selectedOffering = $derived(offerings.find((o) => o.id === Number(form.offering_id)));

  let slots = $state([]);
  let slotsState = $state("idle"); // idle | loading | ready | error

  async function loadSlots() {
    if (!resource || !form.date) return;
    slotsState = "loading";
    const params = new URLSearchParams({ location_id: String(resource.location_id), day: form.date });
    if (venue.uses_party_size && form.party_size) params.set("party_size", String(form.party_size));
    if (venue.uses_services && form.offering_id) params.set("offering_id", String(form.offering_id));
    try {
      const res = await fetch(`${API_BASE}/api/free-slots?${params}`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      slots = await res.json();
      slotsState = "ready";
    } catch {
      slotsState = "error";
    }
  }

  function pickSlot(slot) {
    form.resource_id = slot.resource_id;
    form.time = timeOf(slot.start_at);
  }

  // Zmiana dnia, liczby osób lub usługi unieważnia wcześniej pobrane propozycje.
  $effect(() => {
    form.date;
    form.party_size;
    form.offering_id;
    slotsState = "idle";
  });
</script>

{#if venue.uses_services}
  <div class="form-field">
    <label for={`${idPrefix}-offering`}>Usługa</label>
    <select id={`${idPrefix}-offering`} class="field-input" bind:value={form.offering_id}>
      <option value="">— wybierz —</option>
      {#each offerings as offering (offering.id)}
        <option value={offering.id}>
          {offering.name} ({offering.duration_minutes} min, {offering.price} zł){offering.is_active ? "" : " – nieaktywna"}
        </option>
      {/each}
    </select>
    {#if resource && offerings.length === 0}
      <span class="hint">Ten lokal nie ma jeszcze usług - dodasz je w szczegółach lokalu.</span>
    {/if}
  </div>
{/if}

<div class="form-field">
  <label for={`${idPrefix}-resource`}>{capitalize(venue.resource_singular)}</label>
  <select id={`${idPrefix}-resource`} class="field-input" bind:value={form.resource_id} required>
    {#each resources as item (item.id)}
      <option value={item.id}
        >{venue.use_rooms === false ? item.location_name : `${item.location_name} – ${item.name}`}{item.is_active
          ? ""
          : " (nieaktywny)"}</option
      >
    {/each}
  </select>
  {#if selectedOffering && selectedOffering.resource_ids.length && resource && !selectedOffering.resource_ids.includes(resource.id)}
    <span class="hint warn">Tej usługi nie wykonuje {resource.name}.</span>
  {/if}
</div>

{#if venue.unit === "night"}
  <div class="form-row">
    <div class="form-field">
      <label for={`${idPrefix}-in`}>Przyjazd</label>
      <input id={`${idPrefix}-in`} class="field-input" type="date" bind:value={form.check_in} required />
    </div>
    <div class="form-field">
      <label for={`${idPrefix}-out`}>Wyjazd</label>
      <input id={`${idPrefix}-out`} class="field-input" type="date" bind:value={form.check_out} min={form.check_in} required />
    </div>
  </div>
{:else}
  <div class="form-row">
    <div class="form-field">
      <label for={`${idPrefix}-date`}>Data</label>
      <input id={`${idPrefix}-date`} class="field-input" type="date" bind:value={form.date} required />
    </div>
    <div class="form-field">
      <label for={`${idPrefix}-time`}>Godzina</label>
      <input id={`${idPrefix}-time`} class="field-input" type="time" step="900" bind:value={form.time} required />
    </div>
    {#if venue.uses_party_size}
      <div class="form-field narrow">
        <label for={`${idPrefix}-people`}>Osoby</label>
        <input id={`${idPrefix}-people`} class="field-input" type="number" min="1" max="50" bind:value={form.party_size} required />
      </div>
    {/if}
  </div>

  <div class="slots">
    <button type="button" class="link-btn" onclick={loadSlots} disabled={!resource || slotsState === "loading"}>
      <i class="fa-regular fa-clock"></i>
      {slotsState === "loading" ? "Sprawdzanie..." : "Pokaż wolne godziny w tym dniu"}
    </button>
    {#if slotsState === "error"}
      <span class="hint warn">Nie udało się pobrać wolnych godzin.</span>
    {:else if slotsState === "ready" && slots.length === 0}
      <span class="hint">Brak wolnych terminów (lokal zamknięty albo wszystko zajęte).</span>
    {:else if slotsState === "ready"}
      <div class="slot-chips">
        {#each slots as slot (`${slot.start_at}-${slot.resource_id}`)}
          <button
            type="button"
            class="slot-chip"
            class:selected={form.time === timeOf(slot.start_at) && Number(form.resource_id) === slot.resource_id}
            onclick={() => pickSlot(slot)}
            title={slot.resource_name}
          >
            {timeOf(slot.start_at)}
          </button>
        {/each}
      </div>
    {/if}
  </div>
{/if}

<style>
  .form-field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    flex: 1;
    min-width: 0;
  }

  .form-field.narrow {
    flex: 0 0 90px;
  }

  .form-field label {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
  }

  .form-row {
    display: flex;
    gap: 12px;
  }

  .field-input {
    width: 100%;
    padding: 10px 12px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
  }

  .hint {
    font-size: 12px;
    color: var(--text-500);
  }

  .hint.warn {
    color: var(--pink-text);
  }

  .slots {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .link-btn {
    align-self: flex-start;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: none;
    border: none;
    padding: 0;
    color: var(--text-500);
    font-family: inherit;
    font-size: 13px;
    cursor: pointer;
  }

  .link-btn:hover:not(:disabled) {
    color: var(--pink);
  }

  .slot-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
    max-height: 132px;
    overflow-y: auto;
  }

  .slot-chip {
    padding: 5px 10px;
    border-radius: 999px;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 13px;
    cursor: pointer;
  }

  .slot-chip:hover,
  .slot-chip.selected {
    border-color: var(--pink);
    color: var(--pink);
  }

  @media (max-width: 640px) {
    .form-row {
      flex-wrap: wrap;
    }
  }
</style>
