<script>
  import { fade } from "svelte/transition";
  import { API_BASE } from "./api.js";
  import { capitalizeName } from "./format.js";

  // tab: "rooms" | "history" - sterowany adresem (/cleaning, /cleaning/history)
  let { tab, user, onBack, onTabChange } = $props();

  let isAdmin = $derived(user.role === "administrator");
  let unassigned = $derived(user.role === "room_cleaner" && !user.employer_id);

  let rooms = $state([]);
  let history = $state([]);
  let loading = $state(true);
  let error = $state("");
  let busyRoomId = $state(null);
  let busyEntryId = $state(null);

  async function fetchJson(path) {
    const res = await fetch(`${API_BASE}${path}`, { credentials: "include" });
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }

  async function load() {
    try {
      [rooms, history] = await Promise.all([fetchJson("/api/cleaning/rooms"), fetchJson("/api/cleaning/history")]);
      error = "";
    } catch {
      error = "Nie udało się pobrać danych. Spróbuj odświeżyć stronę.";
    } finally {
      loading = false;
    }
  }

  load();

  // ---------------------------------------------------------------------
  // Lista pokoi
  // ---------------------------------------------------------------------

  let showAll = $state(false);
  let selectedLocation = $state(null);

  let locationOptions = $derived.by(() => {
    const byId = new Map();
    for (const room of rooms) byId.set(room.location_id, room.location_name);
    return [...byId.entries()].map(([id, name]) => ({ id, name }));
  });

  let dirtyCount = $derived(rooms.filter((room) => room.needs_cleaning).length);
  let urgentCount = $derived(rooms.filter((room) => room.urgent).length);

  function toLocalIsoDate(date) {
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${date.getFullYear()}-${month}-${day}`;
  }

  const todayIso = toLocalIsoDate(new Date());

  let cleanedTodayCount = $derived(
    history.filter((entry) => toLocalIsoDate(new Date(entry.cleaned_at)) === todayIso).length,
  );

  // Pogrupowane po obiekcie; w każdym obiekcie najpierw pilne, potem pozostałe do posprzątania.
  let groups = $derived.by(() => {
    const visible = rooms.filter(
      (room) =>
        (showAll || room.needs_cleaning) && (selectedLocation === null || room.location_id === selectedLocation),
    );
    const rank = (room) => (room.urgent ? 0 : room.needs_cleaning ? 1 : 2);
    const byLocation = new Map();
    for (const room of visible) {
      if (!byLocation.has(room.location_id)) {
        byLocation.set(room.location_id, { id: room.location_id, name: room.location_name, address: room.location_address, rooms: [] });
      }
      byLocation.get(room.location_id).rooms.push(room);
    }
    const result = [...byLocation.values()];
    for (const group of result) group.rooms.sort((a, b) => rank(a) - rank(b));
    return result;
  });

  function formatDate(iso) {
    if (!iso) return "–";
    if (iso === todayIso) return "dziś";
    const [year, month, day] = iso.split("-");
    return `${day}.${month}.${year}`;
  }

  function formatDateTime(iso) {
    return new Date(iso).toLocaleString("pl-PL", {
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
  }

  async function markCleaned(room) {
    busyRoomId = room.room_id;
    try {
      const res = await fetch(`${API_BASE}/api/cleaning/rooms/${room.room_id}/clean`, {
        method: "POST",
        credentials: "include",
      });
      // 409 = ktoś inny zdążył już oznaczyć ten pokój; po odświeżeniu lista będzie aktualna.
      if (!res.ok && res.status !== 409) {
        error = "Nie udało się oznaczyć pokoju jako posprzątanego.";
        return;
      }
      await load();
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      busyRoomId = null;
    }
  }

  async function undo(entry) {
    if (!confirm(`Cofnąć oznaczenie pokoju „${entry.room_name}” jako posprzątanego?`)) return;
    busyEntryId = entry.id;
    try {
      const res = await fetch(`${API_BASE}/api/cleaning/history/${entry.id}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!res.ok) error = "Nie udało się cofnąć wpisu.";
      await load();
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      busyEntryId = null;
    }
  }
</script>

<div class="cleaning-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <h1>Sprzątanie <span class="highlight">pokoi</span></h1>
    <p>Pokój trafia na listę po wymeldowaniu gościa i znika z niej, gdy oznaczysz go jako posprzątany.</p>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else}
    {#if error}<div class="form-error">{error}</div>{/if}

    {#if unassigned}
      <div class="empty-state">
        <i class="fa-solid fa-circle-info"></i>
        <p>Twoje konto nie jest przypisane do żadnego obiektu. Poproś administratora o przypisanie.</p>
      </div>
    {:else}
      <div class="stats-row">
        <div class="stat-tile">
          <span class="stat-value">{dirtyCount}</span>
          <span class="stat-label">Do posprzątania</span>
        </div>
        <div class="stat-tile" class:stat-urgent={urgentCount > 0}>
          <span class="stat-value">{urgentCount}</span>
          <span class="stat-label">Pilne – przyjazd dziś</span>
        </div>
        <div class="stat-tile">
          <span class="stat-value">{cleanedTodayCount}</span>
          <span class="stat-label">Posprzątane dziś</span>
        </div>
      </div>

      <div class="tabs" role="tablist">
        <button type="button" class="tab" class:active={tab === "rooms"} role="tab" aria-selected={tab === "rooms"} onclick={() => onTabChange("rooms")}>
          Pokoje
        </button>
        <button type="button" class="tab" class:active={tab === "history"} role="tab" aria-selected={tab === "history"} onclick={() => onTabChange("history")}>
          Historia
        </button>
      </div>

      {#if tab === "rooms"}
        <div class="toolbar">
          <div class="chip-row">
            <button type="button" class="chip" class:active={!showAll} onclick={() => (showAll = false)}>
              Do posprzątania
            </button>
            <button type="button" class="chip" class:active={showAll} onclick={() => (showAll = true)}>
              Wszystkie pokoje
            </button>
          </div>
          {#if locationOptions.length > 1}
            <select class="location-select" bind:value={selectedLocation} aria-label="Filtruj po obiekcie">
              <option value={null}>Wszystkie obiekty</option>
              {#each locationOptions as option (option.id)}
                <option value={option.id}>{option.name}</option>
              {/each}
            </select>
          {/if}
        </div>

        {#if rooms.length === 0}
          <div class="empty-state">
            <i class="fa-solid fa-door-closed"></i>
            <p>W przypisanych obiektach nie ma jeszcze żadnych pokoi.</p>
          </div>
        {:else if groups.length === 0}
          <div class="empty-state" in:fade={{ duration: 200 }}>
            <i class="fa-solid fa-circle-check"></i>
            <p>{showAll ? "Brak pokoi w wybranym obiekcie." : "Wszystko posprzątane – żaden pokój nie czeka na sprzątanie."}</p>
          </div>
        {:else}
          {#each groups as group (group.id)}
            <section class="location-group">
              <div class="location-heading">
                <h2><i class="fa-solid fa-location-dot"></i> {group.name}</h2>
                {#if group.address}<span class="muted">{group.address}</span>{/if}
              </div>

              <div class="room-grid">
                {#each group.rooms as room (room.room_id)}
                  <article class="room-card" class:urgent={room.urgent} class:clean={!room.needs_cleaning}>
                    <div class="room-top">
                      <h3>{room.room_name}</h3>
                      {#if room.urgent}
                        <span class="status-badge status-urgent">Pilne</span>
                      {:else if room.needs_cleaning}
                        <span class="status-badge status-dirty">Do posprzątania</span>
                      {:else}
                        <span class="status-badge status-clean">Czysty</span>
                      {/if}
                    </div>

                    <dl class="room-facts">
                      <div><dt>Wymeldowanie</dt><dd>{formatDate(room.last_checkout)}</dd></div>
                      <div><dt>Następny przyjazd</dt><dd>{formatDate(room.next_check_in)}</dd></div>
                      <div><dt>Miejsca</dt><dd>{room.capacity} os.</dd></div>
                    </dl>

                    {#if room.occupied}
                      <p class="room-note"><i class="fa-solid fa-user"></i> W pokoju trwa pobyt gościa</p>
                    {/if}

                    {#if room.last_cleaned_at}
                      <p class="room-note">
                        <i class="fa-solid fa-broom"></i>
                        Ostatnio: {formatDateTime(room.last_cleaned_at)}{room.last_cleaned_by
                          ? `, ${capitalizeName(room.last_cleaned_by)}`
                          : ""}
                      </p>
                    {/if}

                    {#if room.needs_cleaning}
                      <button
                        type="button"
                        class="btn-primary"
                        disabled={busyRoomId === room.room_id}
                        onclick={() => markCleaned(room)}
                      >
                        <i class="fa-solid fa-check"></i>
                        {busyRoomId === room.room_id ? "Zapisywanie..." : "Oznacz jako posprzątany"}
                      </button>
                    {/if}
                  </article>
                {/each}
              </div>
            </section>
          {/each}
        {/if}
      {:else if history.length === 0}
        <div class="empty-state">
          <i class="fa-solid fa-clock-rotate-left"></i>
          <p>Brak wpisów – historia pojawi się po oznaczeniu pierwszego pokoju.</p>
        </div>
      {:else}
        <div class="table-wrap">
          <table>
            <thead>
              <tr>
                <th>Kiedy</th>
                <th>Pokój</th>
                <th>Obiekt</th>
                {#if isAdmin}<th>Kto</th>{/if}
                <th aria-label="Akcje"></th>
              </tr>
            </thead>
            <tbody>
              {#each history as entry (entry.id)}
                <tr>
                  <td class="nowrap">{formatDateTime(entry.cleaned_at)}</td>
                  <td>{entry.room_name}</td>
                  <td>{entry.location_name}</td>
                  {#if isAdmin}<td>{entry.cleaned_by ? capitalizeName(entry.cleaned_by) : "–"}</td>{/if}
                  <td class="actions">
                    {#if entry.can_undo}
                      <button
                        type="button"
                        class="btn-secondary"
                        disabled={busyEntryId === entry.id}
                        onclick={() => undo(entry)}
                      >
                        <i class="fa-solid fa-rotate-left"></i> Cofnij
                      </button>
                    {/if}
                  </td>
                </tr>
              {/each}
            </tbody>
          </table>
        </div>
      {/if}
    {/if}
  {/if}
</div>

<style>
  .cleaning-page {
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

  .stats-row {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(170px, 1fr));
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

  .stat-tile.stat-urgent {
    border-color: var(--pink);
    background: var(--pink-soft);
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

  .tabs {
    display: inline-flex;
    background: var(--surface-3);
    border-radius: 10px;
    padding: 4px;
    gap: 4px;
    margin-bottom: 20px;
  }

  .tab {
    background: none;
    border: none;
    border-radius: 8px;
    padding: 9px 22px;
    font-size: 14px;
    font-weight: 600;
    color: var(--text-500);
    font-family: inherit;
    cursor: pointer;
  }

  .tab.active {
    background: var(--segment-active);
    color: var(--text-dark);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  }

  .toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
    margin-bottom: 20px;
  }

  .chip-row {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .chip {
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-600);
    border-radius: 999px;
    padding: 7px 14px;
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

  .location-select {
    padding: 9px 12px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    font-size: 14px;
    font-family: inherit;
    background: var(--surface);
  }

  .location-group {
    margin-bottom: 28px;
  }

  .location-heading {
    display: flex;
    align-items: baseline;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }

  .location-heading h2 {
    font-size: 17px;
    font-weight: 700;
  }

  .location-heading h2 i {
    color: var(--pink);
    font-size: 14px;
    margin-right: 4px;
  }

  .location-heading .muted {
    font-size: 13px;
  }

  .room-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(270px, 1fr));
    gap: 16px;
  }

  .room-card {
    display: flex;
    flex-direction: column;
    gap: 12px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 18px;
  }

  .room-card.urgent {
    border-color: var(--pink);
    box-shadow: 0 6px 18px rgba(255, 82, 162, 0.14);
  }

  .room-card.clean {
    background: var(--surface-2);
  }

  .room-top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 10px;
  }

  .room-top h3 {
    font-size: 16px;
    font-weight: 700;
  }

  .status-badge {
    font-size: 11px;
    font-weight: 700;
    border-radius: 999px;
    padding: 3px 10px;
    white-space: nowrap;
  }

  .status-urgent {
    background: var(--pink);
    color: white;
  }

  .status-dirty {
    background: var(--pink-soft);
    color: var(--pink-text);
  }

  .status-clean {
    background: var(--green-soft);
    color: var(--green-text);
  }

  .room-facts {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .room-facts div {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    font-size: 13px;
  }

  .room-facts dt {
    color: var(--text-400);
  }

  .room-facts dd {
    font-weight: 600;
  }

  .room-note {
    font-size: 12.5px;
    color: var(--text-500);
  }

  .room-note i {
    color: var(--pink);
    font-size: 11px;
    margin-right: 4px;
  }

  .btn-primary {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    margin-top: auto;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 12px 18px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.2s ease;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-primary:disabled,
  .btn-secondary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .btn-secondary {
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 7px 14px;
    font-size: 13px;
    font-family: inherit;
    cursor: pointer;
  }

  .btn-secondary:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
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
  }

  td {
    padding: 12px 18px;
    border-bottom: 1px solid var(--border-soft);
  }

  tbody tr:last-child td {
    border-bottom: none;
  }

  .nowrap {
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
  }

  .actions {
    text-align: right;
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
    padding: 56px 20px;
    text-align: center;
    background: var(--surface);
    border: 1px dashed var(--border-gray);
    border-radius: 12px;
    color: var(--text-400);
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
    margin-bottom: 16px;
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

    /* Liczniki jako trzy niskie wiersze: opis po lewej, liczba po prawej. */
    .stats-row {
      grid-template-columns: minmax(0, 1fr);
      gap: 8px;
      margin-bottom: 18px;
    }

    .stat-tile {
      flex-direction: row-reverse;
      align-items: center;
      justify-content: space-between;
      gap: 12px;
      padding: 10px 16px;
    }

    .stat-value {
      font-size: 22px;
    }

    .tabs {
      display: flex;
      margin-bottom: 16px;
    }

    .tab {
      flex: 1;
      padding: 11px 12px;
    }

    .toolbar {
      gap: 12px;
      margin-bottom: 16px;
    }

    .chip {
      padding: 9px 14px;
    }

    .location-select {
      width: 100%;
      padding: 12px;
    }

    .location-group {
      margin-bottom: 22px;
    }

    .room-grid {
      grid-template-columns: minmax(0, 1fr);
      gap: 12px;
    }

    .room-card {
      padding: 16px;
    }

    .room-card .btn-primary {
      padding: 14px 18px;
      font-size: 15px;
    }

    /* Historia: każdy wpis jako karta zamiast wiersza tabeli. */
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
      align-items: baseline;
      gap: 4px 12px;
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
      grid-column: 1 / -1;
      font-size: 13px;
      color: var(--text-500);
    }

    td:nth-child(1) {
      grid-column: 2;
      grid-row: 1;
      font-size: 12.5px;
    }

    td:nth-child(2) {
      grid-column: 1;
      grid-row: 1;
      font-size: 15px;
      font-weight: 700;
      color: var(--text-dark);
    }

    td.actions {
      text-align: left;
    }

    td.actions .btn-secondary {
      margin-top: 8px;
      padding: 10px 16px;
    }
  }
</style>
