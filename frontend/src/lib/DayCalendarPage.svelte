<script>
  import { API_BASE } from "./api.js";
  import { capitalizeName, formatDate } from "./format.js";
  import { capitalize, timeOf } from "./venue.js";

  // Kalendarz dnia dla rezerwacji na godziny: kolumna na każdy zasób (stolik / stanowisko / specjalista).
  let { onBack, venue, onOpenLocations } = $props();

  const HOUR_HEIGHT = 56; // px na godzinę
  const DEFAULT_START_HOUR = 8;
  const DEFAULT_END_HOUR = 22;
  const WEEKDAYS = ["niedziela", "poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota"];

  let bookings = $state([]);
  let resources = $state([]);
  // Wszystkie lokale - także te bez stanowisk, żeby było widać, czego brakuje do kalendarza.
  let locationList = $state([]);
  let loading = $state(true);
  let loadError = $state("");

  function isoDate(date) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  }

  let day = $state(isoDate(new Date()));
  let locationId = $state(null);

  async function load() {
    try {
      const [bookingsRes, resourcesRes, locationsRes] = await Promise.all([
        fetch(`${API_BASE}/api/bookings`, { credentials: "include" }),
        fetch(`${API_BASE}/api/resources`, { credentials: "include" }),
        fetch(`${API_BASE}/api/locations`, { credentials: "include" }),
      ]);
      if (!bookingsRes.ok || !resourcesRes.ok) throw new Error("load failed");
      bookings = await bookingsRes.json();
      resources = await resourcesRes.json();
      if (locationsRes.ok) locationList = (await locationsRes.json()).map((l) => ({ id: l.id, name: l.name }));
      // Startowo lokal, który ma już stanowiska; inaczej pierwszy z listy.
      locationId = resources[0]?.location_id ?? locationList[0]?.id ?? null;
      loadError = "";
    } catch {
      loadError = "Nie udało się wczytać kalendarza. Spróbuj odświeżyć stronę.";
    } finally {
      loading = false;
    }
  }

  load();

  let locations = $derived(
    locationList.length
      ? locationList
      : [...new Map(resources.map((r) => [r.location_id, { id: r.location_id, name: r.location_name }])).values()],
  );
  let currentLocation = $derived(locations.find((l) => l.id === locationId) ?? null);
  let columns = $derived(resources.filter((r) => r.location_id === locationId));
  let dayBookings = $derived(
    bookings.filter((b) => b.location_id === locationId && b.check_in === day),
  );

  function minutesOf(isoDateTime) {
    const [hours, minutes] = timeOf(isoDateTime).split(":").map(Number);
    return hours * 60 + minutes;
  }

  // Zakres osi: domyślnie 8-22, poszerzony, jeśli w tym dniu są rezerwacje wcześniej lub później.
  let startHour = $derived(
    Math.min(DEFAULT_START_HOUR, ...dayBookings.map((b) => Math.floor(minutesOf(b.start_at) / 60))),
  );
  let endHour = $derived(
    Math.max(DEFAULT_END_HOUR, ...dayBookings.map((b) => Math.ceil(minutesOf(b.end_at) / 60) || 24)),
  );
  let hours = $derived(Array.from({ length: endHour - startHour }, (_, i) => startHour + i));

  function blockStyle(booking) {
    const top = ((minutesOf(booking.start_at) - startHour * 60) / 60) * HOUR_HEIGHT;
    // Rezerwacja kończąca się po północy (np. 23:00-01:00) jest ucinana na końcu osi.
    const endMinutes = booking.end_at.slice(0, 10) > day ? endHour * 60 : minutesOf(booking.end_at);
    const height = Math.max(22, ((endMinutes - minutesOf(booking.start_at)) / 60) * HOUR_HEIGHT - 2);
    return `top:${top}px;height:${height}px`;
  }

  function shiftDay(delta) {
    const date = new Date(`${day}T12:00:00`);
    date.setDate(date.getDate() + delta);
    day = isoDate(date);
  }

  let weekday = $derived(WEEKDAYS[new Date(`${day}T12:00:00`).getDay()]);
  let selected = $state(null);
</script>

<div class="day-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <h1>Kalendarz <span class="highlight">dnia</span></h1>
    <p>Rezerwacje w podziale na {venue.resource_plural}.</p>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <div class="form-error">{loadError}</div>
  {:else if locations.length === 0}
    <div class="empty">
      <p>Dodaj lokal na stronie lokalizacji - wtedy pojawi się tu kalendarz.</p>
      {#if onOpenLocations}
        <button type="button" class="btn-secondary" onclick={onOpenLocations}>
          <i class="fa-solid fa-location-dot"></i> Przejdź do lokalizacji
        </button>
      {/if}
    </div>
  {:else}
    <div class="toolbar">
      <div class="day-nav">
        <button type="button" class="icon-btn" onclick={() => shiftDay(-1)} aria-label="Poprzedni dzień">
          <i class="fa-solid fa-chevron-left"></i>
        </button>
        <input type="date" bind:value={day} aria-label="Dzień" />
        <button type="button" class="icon-btn" onclick={() => shiftDay(1)} aria-label="Następny dzień">
          <i class="fa-solid fa-chevron-right"></i>
        </button>
        <button type="button" class="btn-secondary" onclick={() => (day = isoDate(new Date()))}>Dziś</button>
        <span class="day-label">{capitalize(weekday)}, {formatDate(day)} · {dayBookings.length} rez.</span>
      </div>
      {#if locations.length > 1}
        <select bind:value={locationId} aria-label="Lokal">
          {#each locations as location (location.id)}
            <option value={location.id}>{location.name}</option>
          {/each}
        </select>
      {/if}
    </div>

    {#if columns.length === 0}
    <div class="empty">
      <p>
        Lokal „{currentLocation?.name}” nie ma jeszcze pozycji: {venue.resource_plural}. Kalendarz ma osobną kolumnę
        dla każdej z nich - dodaj pierwszą w szczegółach lokalu.
      </p>
      {#if onOpenLocations}
        <button type="button" class="btn-secondary" onclick={onOpenLocations}>
          <i class="fa-solid fa-plus"></i> Dodaj: {venue.resource_singular}
        </button>
      {/if}
    </div>
    {:else}
    <div class="timeline" style={`--cols:${columns.length}`}>
      <div class="corner"></div>
      {#each columns as column (column.id)}
        <div class="col-head" class:inactive={!column.is_active}>{column.name}</div>
      {/each}

      <div class="hours" style={`height:${hours.length * HOUR_HEIGHT}px`}>
        {#each hours as hour (hour)}
          <span style={`top:${(hour - startHour) * HOUR_HEIGHT}px`}>{hour}:00</span>
        {/each}
      </div>
      {#each columns as column (column.id)}
        <div class="col" style={`height:${hours.length * HOUR_HEIGHT}px`}>
          {#each hours as hour (hour)}
            <div class="hour-line" style={`top:${(hour - startHour) * HOUR_HEIGHT}px`}></div>
          {/each}
          {#each dayBookings.filter((b) => b.resource_id === column.id) as booking (booking.id)}
            <button
              type="button"
              class="block"
              class:pending={booking.status === "pending"}
              style={blockStyle(booking)}
              onclick={() => (selected = selected?.id === booking.id ? null : booking)}
            >
              <strong>{timeOf(booking.start_at)}–{timeOf(booking.end_at)}</strong>
              <span>{capitalizeName(booking.guest_name)}</span>
              {#if booking.party_size}<span>{booking.party_size} os.</span>{/if}
              {#if booking.offering_name}<span>{booking.offering_name}</span>{/if}
            </button>
          {/each}
        </div>
      {/each}
    </div>

    {/if}

    {#if selected}
      <div class="details">
        <div>
          <strong>{capitalizeName(selected.guest_name)}</strong>
          {#if selected.status === "pending"}<span class="pill">do potwierdzenia</span>{/if}
        </div>
        <span>{selected.resource_name} · {timeOf(selected.start_at)}–{timeOf(selected.end_at)}</span>
        {#if selected.party_size}<span>{selected.party_size} os.</span>{/if}
        {#if selected.offering_name}<span>{selected.offering_name}</span>{/if}
        {#if selected.guest_phone}<span><i class="fa-solid fa-phone"></i> {selected.guest_phone}</span>{/if}
        <span class="muted">{selected.assistant_name ? `Przyjęta przez: ${selected.assistant_name}` : "Rezerwacja ręczna"}</span>
      </div>
    {/if}
  {/if}
</div>

<style>
  .day-page {
    width: 100%;
    max-width: 1200px;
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
  }

  .back-link:hover {
    color: var(--pink);
  }

  .page-header {
    margin-bottom: 20px;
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

  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 14px;
  }

  .day-nav {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
  }

  .day-label {
    font-weight: 600;
    margin-left: 6px;
  }

  .toolbar input,
  .toolbar select {
    padding: 8px 10px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .icon-btn,
  .btn-secondary {
    background: var(--surface);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 8px 12px;
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
    cursor: pointer;
  }

  .icon-btn:hover,
  .btn-secondary:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .timeline {
    display: grid;
    grid-template-columns: 56px repeat(var(--cols), minmax(140px, 1fr));
    overflow-x: auto;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
  }

  .corner,
  .col-head {
    position: sticky;
    top: 0;
    padding: 10px 8px;
    border-bottom: 1px solid var(--border);
    background: var(--surface);
    font-size: 13px;
    font-weight: 700;
    text-align: center;
    z-index: 1;
  }

  .col-head.inactive {
    color: var(--text-500);
    font-weight: 400;
  }

  .hours,
  .col {
    position: relative;
  }

  .col {
    border-left: 1px solid var(--border-soft);
  }

  .hours span {
    position: absolute;
    right: 8px;
    transform: translateY(-50%);
    font-size: 11px;
    color: var(--text-500);
  }

  .hours span:first-child {
    transform: none;
  }

  .hour-line {
    position: absolute;
    left: 0;
    right: 0;
    border-top: 1px solid var(--border-soft);
  }

  .block {
    position: absolute;
    left: 4px;
    right: 4px;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 1px;
    overflow: hidden;
    padding: 4px 8px;
    border: none;
    border-left: 3px solid var(--pink);
    border-radius: 6px;
    background: var(--pink-soft);
    color: var(--text-800);
    font-family: inherit;
    font-size: 12px;
    text-align: left;
    cursor: pointer;
  }

  .block.pending {
    background: var(--surface-2);
    border-left-style: dashed;
  }

  .details {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 6px 16px;
    margin-top: 14px;
    padding: 14px 18px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    font-size: 14px;
  }

  .pill {
    margin-left: 8px;
    font-size: 11px;
    font-weight: 600;
    color: var(--pink-text);
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    border-radius: 999px;
    padding: 2px 8px;
  }

  .empty {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    padding: 48px 20px;
    text-align: center;
    color: var(--text-500);
    border: 1px dashed var(--border-gray);
    border-radius: 12px;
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
    }
  }
</style>
