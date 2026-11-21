<script>
  import { MAX_RANGES_PER_DAY, WEEKDAYS } from "./hours.js";

  // hours: { mon: [{ open, close }], ... } - edytowane w miejscu (bind:hours).
  let { hours = $bindable() } = $props();

  function toggleDay(key) {
    hours[key] = hours[key].length ? [] : [{ open: "09:00", close: "17:00" }];
  }

  function addRange(key) {
    const ranges = hours[key];
    if (ranges.length >= MAX_RANGES_PER_DAY) return;
    const last = ranges[ranges.length - 1];
    hours[key] = [...ranges, last ? { open: last.close, close: last.close } : { open: "09:00", close: "17:00" }];
  }

  function removeRange(key, index) {
    hours[key] = hours[key].filter((_, i) => i !== index);
  }

  function copyToWorkdays() {
    const source = hours.mon.map((range) => ({ ...range }));
    for (const key of ["tue", "wed", "thu", "fri"]) hours[key] = source.map((range) => ({ ...range }));
  }
</script>

<div class="hours-editor">
  {#each WEEKDAYS as day (day.key)}
    <div class="day-row" class:closed={hours[day.key].length === 0}>
      <label class="day-toggle">
        <input type="checkbox" checked={hours[day.key].length > 0} onchange={() => toggleDay(day.key)} />
        <span>{day.label}</span>
      </label>

      <div class="ranges">
        {#if hours[day.key].length === 0}
          <span class="muted">nieczynne</span>
        {:else}
          {#each hours[day.key] as range, index (index)}
            <div class="range">
              <input type="time" bind:value={range.open} aria-label={`${day.label}: otwarcie`} />
              <span aria-hidden="true">–</span>
              <input type="time" bind:value={range.close} aria-label={`${day.label}: zamknięcie`} />
              {#if hours[day.key].length > 1}
                <button type="button" class="icon-btn" onclick={() => removeRange(day.key, index)} aria-label="Usuń przedział">
                  <i class="fa-solid fa-xmark"></i>
                </button>
              {/if}
            </div>
          {/each}
          {#if hours[day.key].length < MAX_RANGES_PER_DAY}
            <button type="button" class="link-btn" onclick={() => addRange(day.key)}>
              <i class="fa-solid fa-plus"></i> przerwa / kolejny przedział
            </button>
          {/if}
        {/if}
      </div>
    </div>
  {/each}
  <button type="button" class="link-btn copy" onclick={copyToWorkdays}>
    <i class="fa-regular fa-copy"></i> Skopiuj godziny z poniedziałku na wtorek–piątek
  </button>
</div>

<style>
  .hours-editor {
    display: flex;
    flex-direction: column;
    gap: 6px;
  }

  .day-row {
    display: grid;
    grid-template-columns: 150px minmax(0, 1fr);
    align-items: center;
    gap: 12px;
    padding: 6px 0;
    border-bottom: 1px solid var(--border-soft);
  }

  .day-toggle {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
  }

  .day-toggle input {
    accent-color: var(--pink);
  }

  .day-row.closed .day-toggle span {
    color: var(--text-500);
  }

  .ranges {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px 14px;
  }

  .range {
    display: flex;
    align-items: center;
    gap: 6px;
  }

  .range input {
    padding: 6px 8px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .range input:focus {
    outline: none;
    border-color: var(--pink);
  }

  .icon-btn {
    background: none;
    border: none;
    color: var(--text-500);
    cursor: pointer;
    padding: 4px;
  }

  .icon-btn:hover {
    color: var(--pink);
  }

  .link-btn {
    background: none;
    border: none;
    padding: 0;
    color: var(--text-500);
    font-family: inherit;
    font-size: 13px;
    cursor: pointer;
  }

  .link-btn:hover {
    color: var(--pink);
  }

  .copy {
    align-self: flex-start;
    margin-top: 6px;
  }

  .muted {
    color: var(--text-500);
    font-size: 14px;
  }

  @media (max-width: 640px) {
    .day-row {
      grid-template-columns: minmax(0, 1fr);
      gap: 6px;
    }
  }
</style>
