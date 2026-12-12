<script>
  import { API_BASE } from "../api.js";

  const ROLE_LABELS = { client: "Klient", administrator: "Administrator", room_cleaner: "Serwis sprzątający", doctor: "Lekarz" };
  const VENUE_LABELS = {
    accommodation: "Noclegi",
    restaurant: "Restauracja",
    service_point: "Punkt usługowy",
    clinic: "Gabinet",
  };

  let overview = $state(null);
  let users = $state([]);
  let loading = $state(true);
  let error = $state("");

  let search = $state("");
  let roleFilter = $state("all");
  let sortBy = $state("minutes"); // minutes | usage | calls | newest

  async function load() {
    try {
      const [overviewRes, usersRes] = await Promise.all([
        fetch(`${API_BASE}/api/system/overview`, { credentials: "include" }),
        fetch(`${API_BASE}/api/system/users`, { credentials: "include" }),
      ]);
      if (!overviewRes.ok || !usersRes.ok) throw new Error("load failed");
      overview = await overviewRes.json();
      users = await usersRes.json();
    } catch {
      error = "Nie udało się pobrać danych systemu. Spróbuj odświeżyć stronę.";
    } finally {
      loading = false;
    }
  }

  load();

  function usagePercent(user) {
    return user.minutes_included > 0 ? Math.round((user.minutes_used / user.minutes_included) * 100) : 0;
  }

  let visibleUsers = $derived.by(() => {
    const query = search.trim().toLowerCase();
    const filtered = users.filter(
      (user) =>
        (roleFilter === "all" || user.role === roleFilter) &&
        (!query || user.email.toLowerCase().includes(query) || user.full_name.toLowerCase().includes(query)),
    );
    const sorters = {
      minutes: (a, b) => b.minutes_used - a.minutes_used,
      usage: (a, b) => usagePercent(b) - usagePercent(a),
      calls: (a, b) => b.calls - a.calls,
      newest: (a, b) => (b.created_at ?? "").localeCompare(a.created_at ?? ""),
    };
    return [...filtered].sort(sorters[sortBy]);
  });

  let totalUsage = $derived(
    overview && overview.minutes_included > 0 ? Math.round((overview.minutes_used / overview.minutes_included) * 100) : 0,
  );

  function formatDateTime(iso) {
    return iso ? new Date(iso).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short" }) : "—";
  }

  function formatNumber(value) {
    return value.toLocaleString("pl-PL");
  }
</script>

<h1 class="title">Przegląd <span class="highlight">systemu</span></h1>
<p class="muted">Wszystkie konta, ich konfiguracja i zużycie minut rozmów.</p>

{#if loading}
  <p class="muted">Ładowanie...</p>
{:else if error}
  <div class="form-error">{error}</div>
{:else}
  <div class="tiles">
    <div class="tile">
      <span class="tile-value">{overview.clients}</span>
      <span class="tile-label">Klienci</span>
      <span class="tile-sub">{overview.configured_accounts} po konfiguracji</span>
    </div>
    <div class="tile">
      <span class="tile-value">{formatNumber(overview.minutes_used)}</span>
      <span class="tile-label">Wykorzystane minuty</span>
      <span class="tile-sub">z {formatNumber(overview.minutes_included)} ({totalUsage}%)</span>
    </div>
    <div class="tile">
      <span class="tile-value">{overview.calls_total}</span>
      <span class="tile-label">Rozmowy</span>
      <span class="tile-sub">{overview.calls_last_30_days} w ostatnich 30 dniach</span>
    </div>
    <div class="tile">
      <span class="tile-value">{overview.bookings_total}</span>
      <span class="tile-label">Rezerwacje</span>
      <span class="tile-sub">wszystkie konta</span>
    </div>
    <div class="tile">
      <span class="tile-value">{overview.demo_accounts}</span>
      <span class="tile-label">Aktywne konta demo</span>
      <span class="tile-sub">{overview.administrators} adm. · {overview.room_cleaners} sprzątających · {overview.doctors} lekarzy</span>
    </div>
  </div>

  <section class="card">
    <div class="filters">
      <input type="search" placeholder="Szukaj po e-mailu lub nazwie" maxlength="100" bind:value={search} aria-label="Szukaj" />
      <select bind:value={roleFilter} aria-label="Rola">
        <option value="all">Wszystkie role</option>
        <option value="client">Klienci</option>
        <option value="administrator">Administratorzy</option>
        <option value="room_cleaner">Serwis sprzątający</option>
        <option value="doctor">Lekarze</option>
      </select>
      <select bind:value={sortBy} aria-label="Sortowanie">
        <option value="minutes">Najwięcej minut</option>
        <option value="usage">Najwyższe wykorzystanie puli</option>
        <option value="calls">Najwięcej rozmów</option>
        <option value="newest">Najnowsze konta</option>
      </select>
      <span class="muted small">{visibleUsers.length} z {users.length}</span>
    </div>

    <div class="table-wrap">
      <table>
        <thead>
          <tr>
            <th>Użytkownik</th>
            <th>Branża</th>
            <th>Asystenci</th>
            <th class="wide">Minuty</th>
            <th>Rozmowy</th>
            <th>Lokale / rez.</th>
          </tr>
        </thead>
        <tbody>
          {#each visibleUsers as user (user.id)}
            {@const percent = usagePercent(user)}
            <tr>
              <td>
                <strong>{user.full_name || user.email}</strong>
                <span class="muted small block">{user.email}</span>
                <span class="role">{ROLE_LABELS[user.role] ?? user.role}</span>
                {#if user.venue_type && !user.configured}<span class="role warn">przed konfiguracją</span>{/if}
              </td>
              <td>{user.venue_type ? VENUE_LABELS[user.venue_type] : "—"}</td>
              <td>{user.venue_type ? `${user.active_assistants} / ${user.assistants}` : "—"}</td>
              <td class="wide">
                {#if user.minutes_included > 0 || user.minutes_used > 0}
                  <div class="usage">
                    <span>{formatNumber(user.minutes_used)} / {formatNumber(user.minutes_included)} min</span>
                    <span class="bar" aria-hidden="true">
                      <span class="fill" class:high={percent >= 80} class:over={percent >= 100} style={`width:${Math.min(100, percent)}%`}></span>
                    </span>
                    <span class="muted small">{percent}% puli</span>
                  </div>
                {:else}
                  <span class="muted">—</span>
                {/if}
              </td>
              <td>
                {user.calls}
                {#if user.last_call_at}<span class="muted small block">ostatnia {formatDateTime(user.last_call_at)}</span>{/if}
              </td>
              <td>{user.locations} / {user.bookings}</td>
            </tr>
          {:else}
            <tr><td colspan="6" class="muted">Brak kont pasujących do filtrów.</td></tr>
          {/each}
        </tbody>
      </table>
    </div>
  </section>
{/if}

<style>
  .title {
    font-size: 30px;
    font-weight: 700;
    margin-bottom: 6px;
  }

  .muted {
    color: var(--text-500);
  }

  .small {
    font-size: 12px;
  }

  .block {
    display: block;
  }

  .tiles {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(170px, 1fr));
    gap: 12px;
    margin: 22px 0;
  }

  .tile {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 16px 18px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
  }

  .tile-value {
    font-size: 26px;
    font-weight: 800;
  }

  .tile-label {
    font-size: 13px;
    font-weight: 600;
  }

  .tile-sub {
    font-size: 12px;
    color: var(--text-500);
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
  }

  .filters {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    padding: 14px 16px;
    border-bottom: 1px solid var(--border-soft);
  }

  .filters input,
  .filters select {
    padding: 8px 10px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .filters input {
    flex: 1;
    min-width: 200px;
  }

  .table-wrap {
    overflow-x: auto;
  }

  table {
    width: 100%;
    border-collapse: collapse;
    font-size: 14px;
  }

  th,
  td {
    padding: 12px 14px;
    text-align: left;
    vertical-align: top;
    border-bottom: 1px solid var(--border-soft);
  }

  th {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-500);
    white-space: nowrap;
  }

  .wide {
    min-width: 190px;
  }

  .role {
    display: inline-block;
    margin-top: 4px;
    margin-right: 4px;
    padding: 1px 8px;
    border-radius: 999px;
    background: var(--surface-2);
    font-size: 11px;
    font-weight: 600;
  }

  .role.warn {
    background: var(--pink-soft);
    color: var(--pink-text);
  }

  .usage {
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .bar {
    display: block;
    height: 6px;
    border-radius: 999px;
    background: var(--surface-2);
    overflow: hidden;
  }

  .fill {
    display: block;
    height: 100%;
    background: var(--text-500);
  }

  .fill.high {
    background: var(--pink);
  }

  .fill.over {
    background: var(--pink-text);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
  }
</style>
