<script>
  import { formatDate } from "./format.js";

  // dates: ["2026-12-25", ...] - edytowane w miejscu (bind:dates).
  let { dates = $bindable(), max = 100 } = $props();

  let draft = $state("");

  function add() {
    if (!draft || dates.includes(draft) || dates.length >= max) return;
    dates = [...dates, draft].sort();
    draft = "";
  }

  function remove(date) {
    dates = dates.filter((item) => item !== date);
  }
</script>

<div class="closed-dates">
  <div class="add-row">
    <input type="date" bind:value={draft} aria-label="Dzień zamknięcia" />
    <button type="button" class="btn-add" onclick={add} disabled={!draft || dates.length >= max}>
      <i class="fa-solid fa-plus"></i> Dodaj
    </button>
  </div>
  {#if dates.length}
    <ul class="chips">
      {#each dates as date (date)}
        <li class="chip">
          {formatDate(date)}
          <button type="button" onclick={() => remove(date)} aria-label={`Usuń ${formatDate(date)}`}>
            <i class="fa-solid fa-xmark"></i>
          </button>
        </li>
      {/each}
    </ul>
  {:else}
    <p class="muted">Brak dni zamkniętych.</p>
  {/if}
</div>

<style>
  .closed-dates {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .add-row {
    display: flex;
    gap: 8px;
  }

  .add-row input {
    padding: 8px 10px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .btn-add {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 8px 14px;
    font-family: inherit;
    font-size: 14px;
    cursor: pointer;
  }

  .btn-add:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .btn-add:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    list-style: none;
    padding: 0;
    margin: 0;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 4px 6px 4px 12px;
    border-radius: 999px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    font-size: 13px;
  }

  .chip button {
    background: none;
    border: none;
    color: var(--text-500);
    cursor: pointer;
    padding: 2px 4px;
  }

  .chip button:hover {
    color: var(--pink);
  }

  .muted {
    color: var(--text-500);
    font-size: 14px;
  }
</style>
