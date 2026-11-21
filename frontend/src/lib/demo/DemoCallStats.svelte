<script>
  import { API_BASE } from "../api.js";

  // Podstawowe statystyki rozmów testowych + odnośnik do pełnej historii.
  // refreshKey: zmiana przeładowuje statystyki (np. po każdej wymianie zdań w teście rozmowy).
  let { refreshKey = 0, onOpenHistory } = $props();

  let stats = $state(null);
  let error = $state("");

  async function load() {
    try {
      const res = await fetch(`${API_BASE}/api/demo/calls/stats`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      stats = await res.json();
      error = "";
    } catch {
      error = "Nie udało się pobrać statystyk rozmów.";
    }
  }

  $effect(() => {
    refreshKey;
    load();
  });

  function duration(seconds) {
    if (!seconds) return "0 s";
    const minutes = Math.floor(seconds / 60);
    return minutes ? `${minutes} min ${seconds % 60} s` : `${seconds} s`;
  }
</script>

<section class="card stats-card">
  <div class="head">
    <h2><i class="fa-solid fa-chart-simple"></i> Historia rozmów</h2>
    {#if onOpenHistory}
      <button type="button" class="btn-secondary" onclick={onOpenHistory}>
        Zobacz historię rozmów <i class="fa-solid fa-arrow-right"></i>
      </button>
    {/if}
  </div>

  {#if error}
    <div class="form-error">{error}</div>
  {:else if !stats}
    <p class="muted">Ładowanie...</p>
  {:else}
    <div class="tiles">
      <div class="tile">
        <span class="value">{stats.total}</span>
        <span class="label">Rozmowy</span>
        <span class="sub">{stats.last_7_days} w ostatnich 7 dniach</span>
      </div>
      <div class="tile">
        <span class="value">{stats.booked}</span>
        <span class="label">Przyjęte rezerwacje</span>
        <span class="sub">dodane do kalendarza</span>
      </div>
      <div class="tile">
        <span class="value">{stats.handoff}</span>
        <span class="label">Przekierowania</span>
        <span class="sub">prośba o człowieka</span>
      </div>
      <div class="tile">
        <span class="value">{duration(stats.average_duration_seconds)}</span>
        <span class="label">Średni czas rozmowy</span>
        <span class="sub">
          {stats.last_call_at ? `ostatnia ${new Date(stats.last_call_at).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short" })}` : "brak rozmów"}
        </span>
      </div>
    </div>
  {/if}
</section>

<style>
  .head {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .head h2 i {
    color: var(--pink);
    margin-right: 6px;
  }

  .tiles {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 12px;
  }

  .tile {
    display: flex;
    flex-direction: column;
    gap: 2px;
    padding: 14px 16px;
    border-radius: 10px;
    background: var(--surface-2);
  }

  .value {
    font-size: 24px;
    font-weight: 800;
  }

  .label {
    font-size: 13px;
    font-weight: 600;
  }

  .sub {
    font-size: 12px;
    color: var(--text-500);
  }

  @media (max-width: 720px) {
    .tiles {
      grid-template-columns: repeat(2, minmax(0, 1fr));
    }
  }
</style>
