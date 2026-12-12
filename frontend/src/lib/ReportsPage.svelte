<script>
  import { tick } from "svelte";
  import { API_BASE } from "./api.js";
  import OwnerOnly from "./OwnerOnly.svelte";
  import { DEFAULT_VENUE, bookingWhen } from "./venue.js";

  // onOpenPatientCard: tylko gabinety z włączonym modułem „Karta pacjenta”, w pozostałych kontach null.
  let { onBack, venue = DEFAULT_VENUE, initialCallId = null, onOpenPatientCard = null } = $props();

  const OUTCOMES = {
    booked: { label: "Rezerwacja", icon: "fa-calendar-check" },
    handoff: { label: "Przekierowanie do człowieka", icon: "fa-people-arrows" },
    info: { label: "Informacja", icon: "fa-circle-info" },
    failed: { label: "Nieudana", icon: "fa-circle-exclamation" },
  };

  let reports = $state([]);
  let loading = $state(true);
  let loadError = $state("");

  // ---------------------------------------------------------------------
  // Lista raportów - odświeżana w tle: często, gdy podsumowanie się przygotowuje, rzadziej w pozostałym czasie
  // ---------------------------------------------------------------------

  const PENDING_POLL_MS = 3000;
  const IDLE_POLL_MS = 15000;

  let pollTimer = null;
  let destroyed = false;
  // Zmienia się przy każdym zleceniu - odpowiedź listy wysłanej przed zleceniem pokazałaby stary stan.
  let revision = 0;

  async function loadReports() {
    const startedAt = revision;
    try {
      const res = await fetch(`${API_BASE}/api/reports`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      if (startedAt === revision) reports = data;
      loadError = "";
    } catch {
      // Chwilowy błąd odświeżania w tle nie zasłania wczytanych już raportów.
      if (loading) loadError = "Nie udało się pobrać raportów. Odśwież stronę, aby spróbować ponownie.";
    } finally {
      loading = false;
    }
  }

  function schedulePoll() {
    clearTimeout(pollTimer);
    if (destroyed) return;
    const pending = reports.some((report) => report.summary_status === "pending");
    pollTimer = setTimeout(
      async () => {
        if (!document.hidden) await loadReports();
        schedulePoll();
      },
      pending ? PENDING_POLL_MS : IDLE_POLL_MS,
    );
  }

  async function start() {
    await loadReports();
    schedulePoll();
    if (destroyed) return;
    // Powrót z karty pacjenta otwiera rozmowę, z której użytkownik wyszedł.
    const requested = reports.find((report) => report.call_id === initialCallId);
    if (requested) {
      selectReport(requested);
      return;
    }
    // Na komputerze od razu pokazujemy najnowszą rozmowę; na telefonie zaczynamy od listy.
    if (reports.length > 0 && !isNarrow()) selectReport(reports[0]);
  }

  start();

  $effect(() => () => {
    destroyed = true;
    clearTimeout(pollTimer);
  });

  // ---------------------------------------------------------------------
  // Wybrany raport
  // ---------------------------------------------------------------------

  let selectedId = $state(null);
  // Stan podsumowania pochodzi z listy (odświeżanej), transkrypcja i rezerwacje - ze szczegółów.
  let selected = $derived(reports.find((report) => report.call_id === selectedId) ?? null);
  let detail = $state(null);
  let detailError = $state("");
  let workspaceEl = $state();

  function isNarrow() {
    return window.matchMedia("(max-width: 800px)").matches;
  }

  function scrollToWorkspace() {
    if (!isNarrow()) return;
    tick().then(() => workspaceEl?.scrollIntoView({ block: "start" }));
  }

  async function loadDetail(callId) {
    detail = null;
    detailError = "";
    try {
      const res = await fetch(`${API_BASE}/api/reports/${callId}`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      if (selectedId === callId) detail = data;
    } catch {
      if (selectedId === callId) detailError = "Nie udało się wczytać rozmowy.";
    }
  }

  function selectReport(report) {
    selectedId = report.call_id;
    actionError = "";
    loadDetail(report.call_id);
    scrollToWorkspace();
  }

  function backToList() {
    selectedId = null;
    scrollToWorkspace();
  }

  // ---------------------------------------------------------------------
  // Ponowne generowanie podsumowania
  // ---------------------------------------------------------------------

  let requesting = $state(false);
  let actionError = $state("");

  async function regenerate() {
    const callId = selectedId;
    requesting = true;
    actionError = "";
    try {
      const res = await fetch(`${API_BASE}/api/reports/${callId}/summary`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) {
        if (selectedId === callId) {
          actionError =
            res.status === 503
              ? "Generowanie podsumowań nie jest jeszcze skonfigurowane."
              : "Nie udało się zlecić podsumowania. Spróbuj ponownie.";
        }
        return;
      }
      revision += 1;
      reports = reports.map((report) =>
        report.call_id === callId ? { ...report, summary_status: "pending" } : report,
      );
      schedulePoll();
    } catch {
      if (selectedId === callId) actionError = "Nie udało się połączyć z serwerem.";
    } finally {
      requesting = false;
    }
  }

  // ---------------------------------------------------------------------
  // Pomocnicze do widoku
  // ---------------------------------------------------------------------

  function formatDuration(seconds) {
    return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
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

  function callerLabel(report) {
    if (report.caller_number) return report.caller_number;
    return report.is_test ? "Rozmowa próbna" : "Numer nieznany";
  }
</script>

<div class="reports-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-head">
    <h1>Raporty <span class="highlight">z rozmów</span></h1>
    <p>Przebieg każdej zakończonej rozmowy i krótkie podsumowanie, które powstaje automatycznie.</p>
  </div>

  {#if loading}
    <div class="page-loading" role="status">
      <i class="fa-solid fa-circle-notch spinner"></i> Wczytywanie raportów...
    </div>
  {:else if loadError}
    <div class="error-box" role="alert">{loadError}</div>
  {:else if reports.length === 0}
    <div class="empty-state empty-page">
      <i class="fa-solid fa-file-lines"></i>
      <p><strong>Nie ma jeszcze żadnych raportów</strong></p>
      <p>Pierwszy pojawi się tutaj po zakończeniu rozmowy z asystentem.</p>
    </div>
  {:else}
    <div class="workspace" class:has-selection={!!selected} bind:this={workspaceEl}>
      <aside class="pane pane-list">
        <div class="pane-title">
          <span>Rozmowy</span>
          <span class="count-pill">{reports.length}</span>
        </div>
        <div class="pane-scroll">
          {#each reports as report (report.call_id)}
            <button
              type="button"
              class="report-row"
              class:selected={report.call_id === selectedId}
              aria-current={report.call_id === selectedId ? "true" : undefined}
              onclick={() => selectReport(report)}
            >
              <span class="row-top">
                <strong>{callerLabel(report)}</strong>
                <span>{formatDuration(report.duration_seconds)}</span>
              </span>
              <span class="row-date">{formatDateTime(report.started_at)}</span>
              {#if report.summary_status === "pending"}
                <span class="row-note"><i class="fa-solid fa-circle-notch spinner"></i> Przygotowywanie podsumowania...</span>
              {:else if report.summary}
                <span class="row-summary">{report.summary}</span>
              {/if}
            </button>
          {/each}
        </div>
      </aside>

      {#if !selected}
        <div class="pane pane-empty">
          <div class="empty-state">
            <i class="fa-solid fa-comments"></i>
            <p><strong>Wybierz rozmowę z listy</strong></p>
          </div>
        </div>
      {:else}
        <section class="pane pane-chat" aria-label="Przebieg rozmowy">
          <div class="pane-title">
            <button type="button" class="mobile-back" onclick={backToList} aria-label="Wróć do listy rozmów">
              <i class="fa-solid fa-chevron-left"></i>
            </button>
            <span class="chat-title">Przebieg rozmowy</span>
          </div>
          <div class="pane-scroll chat-scroll">
            {#if detailError}
              <div class="error-box" role="alert">
                {detailError}
                <button type="button" class="link-button" onclick={() => loadDetail(selectedId)}>Spróbuj ponownie</button>
              </div>
            {:else if !detail}
              <div class="page-loading" role="status">
                <i class="fa-solid fa-circle-notch spinner"></i> Wczytywanie rozmowy...
              </div>
            {:else if detail.transcript.length === 0}
              <p class="chat-empty">Ta rozmowa nie ma transkrypcji.</p>
            {:else}
              <div class="chat">
                {#each detail.transcript as turn}
                  <div class="bubble-row" class:from-client={turn.role === "user"}>
                    <span class="avatar" aria-hidden="true">
                      <i class="fa-solid {turn.role === 'user' ? 'fa-user' : 'fa-headset'}"></i>
                    </span>
                    <div class="bubble">
                      <span class="bubble-role">{turn.role === "user" ? "Klient" : "Asystent"}</span>
                      <p>{turn.text}</p>
                    </div>
                  </div>
                {/each}
              </div>
            {/if}
          </div>
        </section>

        <aside class="pane pane-info" aria-label="Informacje o rozmowie">
          <div class="pane-scroll info-scroll">
            <section class="summary-card" aria-live="polite" aria-busy={selected.summary_status === "pending"}>
              <h2><i class="fa-solid fa-wand-magic-sparkles"></i> Podsumowanie</h2>

              {#if selected.summary_status === "pending"}
                <div class="skeleton" aria-hidden="true">
                  <span></span>
                  <span></span>
                  <span></span>
                </div>
                <p class="summary-note">Przygotowujemy podsumowanie rozmowy...</p>
              {:else if selected.summary_status === "empty"}
                <p class="summary-note">Klient nic nie powiedział, więc nie ma czego podsumować.</p>
              {:else}
                {#if selected.summary_status === "failed"}
                  <div class="error-box" role="alert">
                    {selected.summary
                      ? "Nie udało się przygotować nowego podsumowania. Poniżej poprzednia wersja."
                      : "Nie udało się przygotować podsumowania."}
                  </div>
                {/if}
                {#if selected.summary}
                  <p class="summary-text">{selected.summary}</p>
                  <p class="summary-note">
                    Wygenerowane przez AI{selected.summary_generated_at
                      ? `, ${formatDateTime(selected.summary_generated_at)}`
                      : ""}
                  </p>
                {:else if selected.summary_status === "missing"}
                  <p class="summary-note">Ta rozmowa nie ma jeszcze podsumowania.</p>
                {/if}
                {#if actionError}<div class="error-box" role="alert">{actionError}</div>{/if}
                <OwnerOnly full>
                  <button type="button" class="btn-secondary" disabled={requesting} onclick={regenerate}>
                    <i class="fa-solid fa-rotate-right" class:spinner={requesting}></i>
                    {selected.summary_status === "missing" ? "Wygeneruj podsumowanie" : "Wygeneruj ponownie"}
                  </button>
                </OwnerOnly>
              {/if}
            </section>

            {#if detail?.bookings.length > 0}
              <section class="info-section">
                <h2>Rezerwacje z rozmowy</h2>
                {#each detail.bookings as booking (booking.id)}
                  <div class="booking">
                    <strong>{booking.guest_name}</strong>
                    <span>{bookingWhen(booking, venue)}</span>
                    <span>{booking.location_name}, {booking.resource_name}</span>
                    <span>{booking.status === "pending" ? "Czeka na potwierdzenie" : "Potwierdzona"}</span>
                    {#if onOpenPatientCard}
                      <button type="button" class="btn-card" onclick={() => onOpenPatientCard(booking)}>
                        <i class="fa-solid fa-file-medical"></i> Karta pacjenta
                      </button>
                    {/if}
                  </div>
                {/each}
              </section>
            {/if}

            <section class="info-section">
              <h2>Podstawowe informacje</h2>
              <dl>
                <div>
                  <dt>Numer klienta</dt>
                  <dd>{callerLabel(selected)}</dd>
                </div>
                <div>
                  <dt>Asystent</dt>
                  <dd>{selected.assistant_name ?? "Usunięty asystent"}</dd>
                </div>
                <div>
                  <dt>Początek</dt>
                  <dd>{formatDateTime(selected.started_at)}</dd>
                </div>
                <div>
                  <dt>Czas trwania</dt>
                  <dd>{formatDuration(selected.duration_seconds)}</dd>
                </div>
                {#if OUTCOMES[selected.outcome]}
                  <div>
                    <dt>Wynik</dt>
                    <dd>
                      <i class="fa-solid {OUTCOMES[selected.outcome].icon}"></i>
                      {OUTCOMES[selected.outcome].label}
                    </dd>
                  </div>
                {/if}
                {#if selected.failure_label}
                  <div>
                    <dt>Powód</dt>
                    <dd>{selected.failure_label}</dd>
                  </div>
                {/if}
              </dl>
            </section>
          </div>
        </aside>
      {/if}
    </div>
  {/if}
</div>

<style>
  .reports-page {
    width: 100%;
  }

  .back-link {
    background: none;
    border: none;
    padding: 0;
    margin-bottom: 18px;
    color: var(--text-500);
    font-size: 14px;
    cursor: pointer;
  }

  .back-link:hover {
    color: var(--pink);
  }

  .page-head {
    margin-bottom: 20px;
  }

  .page-head h1 {
    font-size: 32px;
    font-weight: 700;
    letter-spacing: -0.5px;
    line-height: 1.3;
  }

  .page-head p {
    font-size: 15px;
    color: var(--text-500);
  }

  .page-loading {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    padding: 40px 16px;
    font-size: 14px;
    color: var(--text-500);
  }

  .spinner {
    animation: spin 0.9s linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }

  .workspace {
    display: grid;
    grid-template-columns: 300px minmax(0, 1fr) 340px;
    height: max(540px, calc(100vh - 270px));
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    overflow: hidden;
  }

  .pane {
    display: flex;
    flex-direction: column;
    min-width: 0;
    min-height: 0;
  }

  .pane + .pane {
    border-left: 1px solid var(--border-soft);
  }

  .pane-empty {
    grid-column: 2 / -1;
    align-items: center;
    justify-content: center;
    background: var(--surface-2);
  }

  .pane-title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    min-height: 54px;
    padding: 10px 18px;
    font-size: 15px;
    font-weight: 600;
    color: var(--text-800);
    border-bottom: 1px solid var(--border-soft);
  }

  .chat-title {
    flex: 1;
  }

  .count-pill {
    background: var(--surface-3);
    color: var(--text-500);
    border-radius: 999px;
    padding: 1px 9px;
    font-size: 12px;
  }

  .pane-scroll {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    scrollbar-width: thin;
  }

  /* lista */
  .report-row {
    display: flex;
    flex-direction: column;
    gap: 2px;
    width: 100%;
    padding: 12px 18px;
    background: none;
    border: none;
    border-bottom: 1px solid var(--border-soft);
    color: var(--text-500);
    font-size: 12.5px;
    line-height: 1.45;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease;
  }

  .report-row:hover {
    background: var(--surface-2);
  }

  .report-row.selected {
    background: var(--pink-soft);
  }

  .report-row:focus-visible {
    outline: 2px solid var(--pink);
    outline-offset: -2px;
  }

  .row-top {
    display: flex;
    justify-content: space-between;
    gap: 10px;
    font-variant-numeric: tabular-nums;
  }

  .row-top strong {
    font-size: 14px;
    color: var(--text-dark);
  }

  .row-date {
    font-variant-numeric: tabular-nums;
  }

  .row-summary {
    display: -webkit-box;
    -webkit-box-orient: vertical;
    -webkit-line-clamp: 2;
    line-clamp: 2;
    overflow: hidden;
    margin-top: 4px;
    color: var(--text-600);
  }

  .row-note {
    margin-top: 4px;
    color: var(--pink-text);
  }

  /* rozmowa */
  .pane-chat {
    background: var(--surface-2);
  }

  .chat-scroll {
    padding: 22px;
  }

  .chat-empty {
    padding-top: 30px;
    text-align: center;
    font-size: 14px;
    color: var(--text-500);
  }

  .chat {
    display: flex;
    flex-direction: column;
    gap: 14px;
  }

  .bubble-row {
    display: flex;
    align-items: flex-end;
    gap: 8px;
    max-width: 82%;
  }

  .bubble-row.from-client {
    align-self: flex-end;
    flex-direction: row-reverse;
  }

  .avatar {
    display: flex;
    align-items: center;
    justify-content: center;
    flex-shrink: 0;
    width: 30px;
    height: 30px;
    border-radius: 50%;
    background: var(--pink-soft-2);
    color: var(--pink-text);
    font-size: 12px;
  }

  .from-client .avatar {
    background: var(--surface-4);
    color: var(--text-600);
  }

  .bubble {
    min-width: 0;
    padding: 10px 14px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px 16px 16px 4px;
  }

  .from-client .bubble {
    background: var(--strong-bg);
    border-color: var(--strong-bg);
    color: var(--on-strong);
    border-radius: 16px 16px 4px 16px;
  }

  .bubble-role {
    font-size: 12px;
    font-weight: 600;
    opacity: 0.7;
  }

  .bubble p {
    font-size: 14px;
    line-height: 1.55;
    overflow-wrap: anywhere;
  }

  /* panel informacji */
  .info-scroll {
    padding: 18px;
  }

  .summary-card {
    padding: 16px;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    border-radius: 12px;
  }

  .pane-info h2 {
    margin-bottom: 10px;
    font-size: 15px;
    font-weight: 600;
    color: var(--text-dark);
  }

  .summary-card h2 i,
  dd i {
    color: var(--pink);
  }

  .summary-text {
    font-size: 14px;
    color: var(--text-800);
    overflow-wrap: anywhere;
  }

  .summary-note {
    margin-top: 8px;
    font-size: 12.5px;
    color: var(--text-500);
  }

  .skeleton {
    display: flex;
    flex-direction: column;
    gap: 9px;
    padding: 4px 0;
  }

  .skeleton span {
    height: 12px;
    border-radius: 6px;
    background: linear-gradient(90deg, var(--pink-soft-2) 25%, var(--pink-soft-3) 50%, var(--pink-soft-2) 75%);
    background-size: 200% 100%;
    animation: shimmer 1.4s linear infinite;
  }

  .skeleton span:last-child {
    width: 60%;
  }

  @keyframes shimmer {
    from {
      background-position: 200% 0;
    }
    to {
      background-position: 0 0;
    }
  }

  .btn-secondary {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    width: 100%;
    margin-top: 12px;
    padding: 10px 16px;
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 10px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
  }

  .btn-secondary:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .btn-secondary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .info-section {
    margin-top: 22px;
  }

  dl > div {
    display: flex;
    justify-content: space-between;
    gap: 16px;
    padding: 9px 0;
    border-bottom: 1px solid var(--border-soft);
    font-size: 13.5px;
  }

  dl > div:last-child {
    border-bottom: none;
  }

  dt {
    flex-shrink: 0;
    color: var(--text-500);
  }

  dd {
    min-width: 0;
    color: var(--text-dark);
    font-weight: 500;
    text-align: right;
    overflow-wrap: anywhere;
    font-variant-numeric: tabular-nums;
  }

  .booking {
    display: flex;
    flex-direction: column;
    padding: 10px 0;
    border-bottom: 1px solid var(--border-soft);
    font-size: 13px;
    color: var(--text-500);
  }

  .booking:last-child {
    border-bottom: none;
  }

  .booking strong {
    font-size: 14px;
    color: var(--text-dark);
  }

  .btn-card {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    margin-top: 10px;
    padding: 11px 16px;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 10px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: background-color 0.2s ease;
  }

  .btn-card:hover {
    background: var(--pink);
  }

  /* stany */
  .error-box {
    margin: 8px 0;
    padding: 9px 12px;
    background: var(--surface);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    border-radius: 10px;
    font-size: 13px;
  }

  .link-button {
    background: none;
    border: none;
    color: inherit;
    font-size: inherit;
    font-weight: 600;
    text-decoration: underline;
    cursor: pointer;
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    padding: 44px 24px;
    text-align: center;
    color: var(--text-500);
    font-size: 14px;
  }

  .empty-state > i {
    font-size: 26px;
    color: var(--text-200);
  }

  .empty-state strong {
    color: var(--text-dark);
    font-size: 16px;
  }

  .empty-page {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
  }

  .mobile-back {
    display: none;
    width: 40px;
    height: 40px;
    border-radius: 50%;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-600);
    cursor: pointer;
  }

  @media (max-width: 1150px) {
    .workspace {
      grid-template-columns: 250px minmax(0, 1fr) 280px;
    }
  }

  @media (max-width: 800px) {
    .page-head h1 {
      font-size: 26px;
    }

    .workspace {
      grid-template-columns: minmax(0, 1fr);
      height: auto;
      /* Zapas na przyklejony nagłówek przy przewijaniu do wybranej rozmowy. */
      scroll-margin-top: 112px;
    }

    .pane + .pane {
      border-left: none;
    }

    /* Na telefonie lista i szczegóły zastępują się nawzajem. */
    .workspace.has-selection .pane-list,
    .workspace:not(.has-selection) .pane-empty {
      display: none;
    }

    .mobile-back {
      display: block;
    }

    .chat-scroll {
      max-height: 65dvh;
      padding: 16px;
    }

    .bubble-row {
      max-width: 92%;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .spinner,
    .skeleton span {
      animation-duration: 3s;
    }
  }
</style>
