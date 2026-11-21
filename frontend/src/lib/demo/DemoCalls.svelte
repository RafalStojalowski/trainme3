<script>
  import { API_BASE } from "../api.js";
  import DemoCallStats from "./DemoCallStats.svelte";

  // Historia rozmów testowych wersji pokazowej: lista rozmów i transkrypcja wybranej.
  let { onBack } = $props();

  const OUTCOMES = {
    booked: { label: "Rezerwacja", icon: "fa-calendar-check" },
    handoff: { label: "Przekierowanie", icon: "fa-people-arrows" },
    info: { label: "Informacja", icon: "fa-circle-info" },
  };

  let calls = $state([]);
  let loading = $state(true);
  let error = $state("");
  let selectedId = $state(null);
  let outcomeFilter = $state("all");

  async function load() {
    try {
      const res = await fetch(`${API_BASE}/api/demo/calls`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      calls = await res.json();
      selectedId = calls[0]?.id ?? null;
    } catch {
      error = "Nie udało się pobrać historii rozmów.";
    } finally {
      loading = false;
    }
  }

  load();

  let visible = $derived(outcomeFilter === "all" ? calls : calls.filter((call) => call.outcome === outcomeFilter));
  let selected = $derived(calls.find((call) => call.id === selectedId) ?? null);

  function when(iso) {
    return new Date(iso).toLocaleString("pl-PL", { dateStyle: "medium", timeStyle: "short" });
  }

  function duration(seconds) {
    const minutes = Math.floor(seconds / 60);
    return minutes ? `${minutes} min ${seconds % 60} s` : `${seconds} s`;
  }

  // Pierwsza wypowiedź rozmówcy jako tytuł rozmowy na liście.
  function firstQuestion(call) {
    return call.transcript.find((turn) => turn.role === "user")?.text ?? "";
  }
</script>

<button type="button" class="back-link" onclick={onBack}>
  <i class="fa-solid fa-arrow-left"></i> Wróć do asystenta
</button>
<h1 class="page-title">Historia rozmów</h1>
<p class="muted">Rozmowy testowe z Twoim asystentem. W wersji docelowej trafiają tu prawdziwe połączenia telefoniczne.</p>

<DemoCallStats />

{#if loading}
  <p class="muted">Ładowanie...</p>
{:else if error}
  <div class="form-error">{error}</div>
{:else if calls.length === 0}
  <section class="card empty">
    <i class="fa-regular fa-comments"></i>
    <p>Nie ma jeszcze rozmów. Przetestuj asystenta na stronie „Wirtualny asystent”.</p>
    <button type="button" class="btn-primary" onclick={onBack}>Przetestuj rozmowę</button>
  </section>
{:else}
  <div class="layout">
    <section class="card list-card">
      <select bind:value={outcomeFilter} aria-label="Wynik rozmowy">
        <option value="all">Wszystkie wyniki</option>
        {#each Object.entries(OUTCOMES) as [key, outcome] (key)}
          <option value={key}>{outcome.label}</option>
        {/each}
      </select>
      <ul class="list">
        {#each visible as call (call.id)}
          <li>
            <button type="button" class:active={call.id === selectedId} onclick={() => (selectedId = call.id)}>
              <span class="row">
                <span class="outcome {call.outcome}"><i class="fa-solid {OUTCOMES[call.outcome]?.icon}"></i> {OUTCOMES[call.outcome]?.label}</span>
                <span class="muted small">{duration(call.duration_seconds)}</span>
              </span>
              <span class="question">{firstQuestion(call)}</span>
              <span class="muted small">{when(call.started_at)}</span>
            </button>
          </li>
        {:else}
          <li class="muted small">Brak rozmów z tym wynikiem.</li>
        {/each}
      </ul>
    </section>

    <section class="card transcript-card">
      {#if selected}
        <div class="transcript-head">
          <h2>Rozmowa z {when(selected.started_at)}</h2>
          <span class="muted small">{selected.user_turns} wypowiedzi rozmówcy · {duration(selected.duration_seconds)}</span>
        </div>
        <div class="transcript">
          {#each selected.transcript as turn, index (index)}
            <div class="bubble-row {turn.role}">
              <span class="speaker">{turn.role === "user" ? "Rozmówca" : "Asystent"}</span>
              <div class="bubble">{turn.text}</div>
            </div>
          {/each}
        </div>
      {:else}
        <p class="muted">Wybierz rozmowę z listy.</p>
      {/if}
    </section>
  </div>
{/if}

<style>
  .back-link {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 16px;
    border: none;
    background: none;
    color: var(--text-500);
    font-family: inherit;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
  }

  .back-link:hover {
    color: var(--pink);
  }

  .empty {
    align-items: center;
    text-align: center;
  }

  .empty i {
    font-size: 28px;
    color: var(--text-500);
  }

  .empty .btn-primary {
    align-self: center;
  }

  .layout {
    display: grid;
    grid-template-columns: minmax(260px, 1fr) 2fr;
    gap: 18px;
    align-items: start;
  }

  .list-card select {
    padding: 8px 10px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .list {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 6px;
    max-height: 560px;
    overflow-y: auto;
  }

  .list button {
    width: 100%;
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 10px 12px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    text-align: left;
    cursor: pointer;
  }

  .list button.active {
    border-color: var(--pink);
    background: var(--pink-soft);
  }

  .row {
    display: flex;
    justify-content: space-between;
    gap: 8px;
  }

  .outcome {
    font-size: 12px;
    font-weight: 700;
  }

  .outcome.booked i {
    color: var(--pink);
  }

  .question {
    font-size: 14px;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
  }

  .transcript-head h2 {
    margin-bottom: 2px;
  }

  .transcript {
    display: flex;
    flex-direction: column;
    gap: 12px;
    max-height: 560px;
    overflow-y: auto;
  }

  .bubble-row {
    display: flex;
    flex-direction: column;
    gap: 3px;
    max-width: 85%;
  }

  .bubble-row.user {
    align-self: flex-end;
    align-items: flex-end;
  }

  .speaker {
    font-size: 11px;
    font-weight: 700;
    color: var(--text-500);
  }

  .bubble {
    padding: 10px 14px;
    border-radius: 14px;
    font-size: 15px;
    line-height: 1.45;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .bubble-row.assistant .bubble {
    background: var(--surface-2);
    border-bottom-left-radius: 4px;
  }

  .bubble-row.user .bubble {
    background: var(--strong-bg);
    color: var(--on-strong);
    border-bottom-right-radius: 4px;
  }

  @media (max-width: 820px) {
    .layout {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
