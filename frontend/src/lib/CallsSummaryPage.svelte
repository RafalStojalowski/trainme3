<script>
  import { tick } from "svelte";
  import { API_BASE } from "./api.js";
  import OwnerOnly from "./OwnerOnly.svelte";
  import BookingFields from "./BookingFields.svelte";
  import {
    DEFAULT_VENUE,
    bookingFormError,
    bookingPayload,
    bookingToForm,
    emptyBookingForm,
    loadOfferingsByLocation,
  } from "./venue.js";

  let { onBack, reservationsEnabled = true, venue = DEFAULT_VENUE } = $props();

  let calls = $state([]);
  let assistants = $state([]);
  let rooms = $state([]);
  let offeringsByLocation = $state({});
  let loading = $state(true);
  let loadError = $state("");

  async function fetchJson(path) {
    const res = await fetch(`${API_BASE}${path}`, { credentials: "include" });
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }

  async function load() {
    try {
      let offerings = {};
      [calls, assistants, rooms] = await Promise.all([
        fetchJson("/api/calls"),
        fetchJson("/api/assistants"),
        // Pokoje są potrzebne tylko do formularza rezerwacji (moduł „Kalendarz i rezerwacje”).
        reservationsEnabled ? fetchJson("/api/resources") : Promise.resolve([]),
      ]);
      if (reservationsEnabled && venue.uses_services) offerings = await loadOfferingsByLocation(rooms);
      offeringsByLocation = offerings;
      loadError = "";
    } catch {
      loadError = "Nie udało się pobrać rozmów. Spróbuj odświeżyć stronę.";
    } finally {
      loading = false;
    }
  }

  load();

  // ---------------------------------------------------------------------
  // Podsumowanie per asystent
  // ---------------------------------------------------------------------

  function pendingIn(call) {
    return call.bookings.filter((reservation) => reservation.status === "pending").length;
  }

  function summarize(list) {
    return {
      calls: list.length,
      seconds: list.reduce((sum, call) => sum + call.duration_seconds, 0),
      reservations: list.reduce((sum, call) => sum + call.bookings.length, 0),
      pending: list.reduce((sum, call) => sum + pendingIn(call), 0),
    };
  }

  let totals = $derived(summarize(calls));

  // Każdy asystent (także bez rozmów) + rozmowy po usuniętych asystentach.
  let assistantSummaries = $derived.by(() => {
    const rows = assistants.map((assistant) => ({
      id: assistant.id,
      name: assistant.name,
      ...summarize(calls.filter((call) => call.assistant_id === assistant.id)),
    }));
    const orphaned = calls.filter((call) => !assistants.some((assistant) => assistant.id === call.assistant_id));
    if (orphaned.length > 0) rows.push({ id: "removed", name: "Usunięci asystenci", ...summarize(orphaned) });
    return rows;
  });

  let assistantFilter = $state("all"); // "all" | id asystenta | "removed"
  let onlyPending = $state(false);

  let visibleCalls = $derived(
    calls.filter((call) => {
      if (onlyPending && pendingIn(call) === 0) return false;
      if (assistantFilter === "all") return true;
      if (assistantFilter === "removed") return !assistants.some((assistant) => assistant.id === call.assistant_id);
      return call.assistant_id === assistantFilter;
    }),
  );

  function formatDuration(seconds) {
    const minutes = Math.floor(seconds / 60);
    const rest = String(seconds % 60).padStart(2, "0");
    return `${minutes}:${rest}`;
  }

  function formatMinutes(seconds) {
    return `${Math.round(seconds / 60)} min`;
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

  // ---------------------------------------------------------------------
  // Wybrana rozmowa: nagranie + formularze rezerwacji
  // ---------------------------------------------------------------------

  let selectedId = $state(null);
  let selectedCall = $derived(calls.find((call) => call.id === selectedId) ?? null);

  let recordingUrl = $state("");
  let recordingState = $state("none"); // "none" | "loading" | "ready" | "error"

  // Formularze: klucz = id rezerwacji albo "new" dla dopisywanej ręcznie.
  let forms = $state({});
  let formErrors = $state({});
  let savedKey = $state(null);
  let busyKey = $state(null);

  function toForm(reservation) {
    return bookingToForm(reservation);
  }

  function resetForms(call) {
    forms = Object.fromEntries(call.bookings.map((reservation) => [reservation.id, toForm(reservation)]));
    formErrors = {};
    savedKey = null;
  }

  async function loadRecording(call) {
    if (recordingUrl) URL.revokeObjectURL(recordingUrl);
    recordingUrl = "";
    if (!call.has_recording) {
      recordingState = "none";
      return;
    }
    recordingState = "loading";
    try {
      // Nagranie jest chronione sesją, więc pobieramy je z ciasteczkiem i odtwarzamy z pamięci.
      const res = await fetch(`${API_BASE}/api/calls/${call.id}/recording`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      const url = URL.createObjectURL(await res.blob());
      if (selectedId !== call.id) {
        URL.revokeObjectURL(url);
        return;
      }
      recordingUrl = url;
      recordingState = "ready";
    } catch {
      if (selectedId === call.id) recordingState = "error";
    }
  }

  function selectCall(call) {
    selectedId = call.id;
    resetForms(call);
    loadRecording(call);
    scrollToWorkspace();
  }

  // Na telefonie lista i szczegóły rozmowy zastępują się nawzajem - po przełączeniu
  // wracamy na początek obszaru roboczego, zamiast zostawać w połowie poprzedniego widoku.
  let workspaceEl = $state();

  function scrollToWorkspace() {
    if (!window.matchMedia("(max-width: 800px)").matches) return;
    tick().then(() => workspaceEl?.scrollIntoView({ block: "start" }));
  }

  function backToList() {
    selectedId = null;
    scrollToWorkspace();
  }

  $effect(() => () => {
    if (recordingUrl) URL.revokeObjectURL(recordingUrl);
  });

  function startNewReservation() {
    const today = new Date();
    const iso = `${today.getFullYear()}-${String(today.getMonth() + 1).padStart(2, "0")}-${String(today.getDate()).padStart(2, "0")}`;
    forms = {
      ...forms,
      new: { ...emptyBookingForm(rooms, iso), guest_phone: selectedCall?.caller_number ?? "" },
    };
  }

  function cancelNewReservation() {
    const { new: _removed, ...rest } = forms;
    forms = rest;
    formErrors = { ...formErrors, new: "" };
  }

  function validate(form) {
    return bookingFormError(form, venue);
  }

  async function send(key, method, path) {
    const form = forms[key];
    const problem = validate(form);
    formErrors = { ...formErrors, [key]: problem };
    if (problem) return null;

    busyKey = key;
    savedKey = null;
    try {
      const res = await fetch(`${API_BASE}${path}`, {
        method,
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(bookingPayload(form, venue, String(form.guest_phone).trim() || null)),
      });
      if (res.status === 409) {
        const body = await res.json().catch(() => ({}));
        formErrors = {
          ...formErrors,
          [key]:
            body.detail === "Room needs cleaning"
              ? "Pokój czeka na sprzątanie - nie przyjmie pobytu zaczynającego się dziś."
              : venue.unit === "slot" && typeof body.detail === "string"
                ? body.detail
                : "Ten termin jest już zajęty.",
        };
        return null;
      }
      if (!res.ok) {
        formErrors = { ...formErrors, [key]: "Nie udało się zapisać rezerwacji." };
        return null;
      }
      return await res.json();
    } catch {
      formErrors = { ...formErrors, [key]: "Nie udało się połączyć z serwerem." };
      return null;
    } finally {
      busyKey = null;
    }
  }

  // Podmienia rezerwację w wybranej rozmowie bez przeładowywania całej listy.
  function applyReservation(saved, { removeId = null } = {}) {
    calls = calls.map((call) => {
      if (call.id !== selectedId) return call;
      let reservations = call.bookings.filter((item) => item.id !== removeId);
      if (saved) {
        reservations = reservations.some((item) => item.id === saved.id)
          ? reservations.map((item) => (item.id === saved.id ? saved : item))
          : [...reservations, saved];
      }
      return { ...call, bookings: reservations };
    });
  }

  async function confirmReservation(reservation) {
    const saved = await send(reservation.id, "POST", `/api/bookings/${reservation.id}/confirm`);
    if (!saved) return;
    applyReservation(saved);
    forms = { ...forms, [saved.id]: toForm(saved) };
    savedKey = saved.id;
  }

  async function saveReservation(reservation) {
    const saved = await send(reservation.id, "PATCH", `/api/bookings/${reservation.id}`);
    if (!saved) return;
    applyReservation(saved);
    forms = { ...forms, [saved.id]: toForm(saved) };
    savedKey = saved.id;
  }

  async function createReservation() {
    const saved = await send("new", "POST", `/api/calls/${selectedId}/bookings`);
    if (!saved) return;
    applyReservation(saved);
    const { new: _removed, ...rest } = forms;
    forms = { ...rest, [saved.id]: toForm(saved) };
    savedKey = saved.id;
  }

  async function rejectReservation(reservation) {
    if (!confirm(`Odrzucić rezerwację gościa ${reservation.guest_name}? Termin zostanie zwolniony.`)) return;
    busyKey = reservation.id;
    try {
      const res = await fetch(`${API_BASE}/api/bookings/${reservation.id}`, {
        method: "DELETE",
        credentials: "include",
      });
      if (!res.ok) {
        formErrors = { ...formErrors, [reservation.id]: "Nie udało się odrzucić rezerwacji." };
        return;
      }
      applyReservation(null, { removeId: reservation.id });
      const { [reservation.id]: _removed, ...rest } = forms;
      forms = rest;
    } catch {
      formErrors = { ...formErrors, [reservation.id]: "Nie udało się połączyć z serwerem." };
    } finally {
      busyKey = null;
    }
  }
  // ---------------------------------------------------------------------
  // Pomocnicze do widoku: grupowanie po dniach, awatary asystentów
  // ---------------------------------------------------------------------

  function dayKey(date) {
    return `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;
  }

  function dayLabel(iso) {
    const date = new Date(iso);
    const today = new Date();
    const yesterday = new Date(today.getFullYear(), today.getMonth(), today.getDate() - 1);
    if (dayKey(date) === dayKey(today)) return "Dziś";
    if (dayKey(date) === dayKey(yesterday)) return "Wczoraj";
    return date.toLocaleDateString("pl-PL", { day: "numeric", month: "long", year: "numeric" });
  }

  // Rozmowy są już posortowane od najnowszej, więc wystarczy ciąć listę przy zmianie dnia.
  let groupedCalls = $derived.by(() => {
    const groups = [];
    for (const call of visibleCalls) {
      const label = dayLabel(call.started_at);
      if (groups.at(-1)?.label !== label) groups.push({ label, calls: [] });
      groups.at(-1).calls.push(call);
    }
    return groups;
  });

  function formatTime(iso) {
    return new Date(iso).toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
  }
</script>

{#snippet reservationFields(key)}
  <div class="form-field">
    <label for={`guest-${key}`}>Imię i nazwisko gościa</label>
    <input id={`guest-${key}`} class="field-input" type="text" maxlength="255" bind:value={forms[key].guest_name} />
  </div>
  <div class="form-field">
    <label for={`phone-${key}`}>Telefon</label>
    <input id={`phone-${key}`} class="field-input" type="tel" maxlength="32" bind:value={forms[key].guest_phone} />
  </div>
  <BookingFields bind:form={forms[key]} resources={rooms} {venue} {offeringsByLocation} idPrefix={`call-${key}`} />
  {#if formErrors[key]}<div class="form-error">{formErrors[key]}</div>{/if}
{/snippet}

<div class="calls-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <div class="form-error">{loadError}</div>
  {:else}
    <!-- Nagłówek z liczbami w jednym pasku -->
    <header class="hero">
      <span class="hero-blob" aria-hidden="true"></span>
      <div class="hero-text">
        <h1>Podsumowania <span class="highlight">rozmów</span></h1>
        <p>Transkrypcje, nagrania i rezerwacje przyjęte przez asystentów.</p>
      </div>
      <div class="kpis">
        <div class="kpi">
          <span class="kpi-value">{totals.calls}</span>
          <span class="kpi-label">rozmowy</span>
        </div>
        <div class="kpi">
          <span class="kpi-value">{Math.round(totals.seconds / 60)}<small>min</small></span>
          <span class="kpi-label">łączny czas</span>
        </div>
        <div class="kpi">
          <span class="kpi-value">{totals.reservations}</span>
          <span class="kpi-label">rezerwacje</span>
        </div>
        <button
          type="button"
          class="kpi kpi-button"
          class:kpi-alert={totals.pending > 0}
          class:active={onlyPending}
          onclick={() => (onlyPending = !onlyPending)}
          aria-pressed={onlyPending}
          title="Pokaż tylko rozmowy z rezerwacją do potwierdzenia"
        >
          <span class="kpi-value">{totals.pending}</span>
          <span class="kpi-label">do potwierdzenia {#if onlyPending}<i class="fa-solid fa-filter"></i>{/if}</span>
        </button>
      </div>
    </header>

    <!-- Asystenci jako przewijany pasek -->
    <div class="assistant-list" role="tablist" aria-label="Asystenci">
      <button
        type="button"
        class="assistant-item"
        class:active={assistantFilter === "all"}
        role="tab"
        aria-selected={assistantFilter === "all"}
        onclick={() => (assistantFilter = "all")}
      >
        <span class="item-blob" aria-hidden="true"></span>
        <span class="item-icon"><i class="fa-solid fa-layer-group"></i></span>
        <span class="item-text">
          <strong>Wszyscy asystenci</strong>
          <span>{totals.calls} rozmów · {formatMinutes(totals.seconds)}</span>
        </span>
      </button>
      {#each assistantSummaries as summary (summary.id)}
        <button
          type="button"
          class="assistant-item"
          class:active={assistantFilter === summary.id}
          role="tab"
          aria-selected={assistantFilter === summary.id}
          onclick={() => (assistantFilter = summary.id)}
        >
          <span class="item-blob" aria-hidden="true"></span>
          <span class="item-icon"><i class="fa-solid fa-headset"></i></span>
          <span class="item-text">
            <strong>{summary.name}</strong>
            <span>{summary.calls} rozmów · {formatMinutes(summary.seconds)}</span>
          </span>
          {#if summary.pending > 0}
            <span class="item-pending" title="Rezerwacje do potwierdzenia">{summary.pending} do potwierdzenia</span>
          {/if}
        </button>
      {/each}
    </div>

    <!-- Obszar roboczy: lista | rozmowa | podsumowanie -->
    <div
      class="workspace"
      class:has-selection={!!selectedCall}
      class:no-summary={!reservationsEnabled}
      bind:this={workspaceEl}
    >
      <aside class="pane pane-list">
        <div class="pane-title">
          <span>Rozmowy</span>
          <span class="count-pill">{visibleCalls.length}</span>
        </div>
        <div class="pane-scroll">
          {#each groupedCalls as group (group.label)}
            <div class="day-label">{group.label}</div>
            {#each group.calls as call (call.id)}
              <button type="button" class="call-row" class:selected={call.id === selectedId} onclick={() => selectCall(call)}>
                <span class="call-time">{formatTime(call.started_at)}</span>
                <span class="call-main">
                  <strong>{call.assistant_name ?? "Usunięty asystent"}</strong>
                  <span>{call.caller_number ?? "numer nieznany"}</span>
                </span>
                <span class="call-side">
                  <span class="call-duration">{formatDuration(call.duration_seconds)}</span>
                  <span class="call-icons">
                    {#if call.has_recording}<i class="fa-solid fa-microphone" title="Jest nagranie"></i>{/if}
                    {#if call.status === "in_progress"}
                      <span class="dot dot-live" title="Rozmowa w trakcie"></span>
                    {:else if pendingIn(call) > 0}
                      <span class="dot dot-pending" title="Rezerwacja do potwierdzenia"></span>
                    {:else if call.bookings.length > 0}
                      <span class="dot dot-confirmed" title="Rezerwacja potwierdzona"></span>
                    {/if}
                  </span>
                </span>
              </button>
            {/each}
          {:else}
            <div class="empty-state">
              <i class="fa-solid fa-phone-slash"></i>
              <p>{calls.length === 0 ? "Asystenci nie przeprowadzili jeszcze żadnej rozmowy." : "Brak rozmów dla wybranych filtrów."}</p>
            </div>
          {/each}
        </div>
      </aside>

      {#if !selectedCall}
        <div class="pane pane-empty">
          <div class="empty-state">
            <span class="empty-icon"><i class="fa-solid fa-comments"></i></span>
            <p><strong>Wybierz rozmowę z listy</strong></p>
            <p>Zobaczysz transkrypcję, nagranie i rezerwację do potwierdzenia.</p>
          </div>
        </div>
      {:else}
        <section class="pane pane-conversation">
          <div class="conversation-head">
            <button type="button" class="mobile-back" onclick={backToList} aria-label="Wróć do listy rozmów">
              <i class="fa-solid fa-chevron-left"></i>
            </button>
            <div class="conversation-title">
              <span class="eyebrow">Rozmowa #{selectedCall.id}</span>
              <h2>{selectedCall.assistant_name ?? "Usunięty asystent"}</h2>
            </div>
            <div class="meta-chips">
              <span class="meta-chip"><i class="fa-regular fa-calendar"></i> {formatDateTime(selectedCall.started_at)}</span>
              <span class="meta-chip"><i class="fa-regular fa-clock"></i> {formatDuration(selectedCall.duration_seconds)}</span>
              <span class="meta-chip"><i class="fa-solid fa-phone"></i> {selectedCall.caller_number ?? "numer nieznany"}</span>
            </div>
          </div>

          <div class="player" class:player-empty={recordingState !== "ready"}>
            <span class="player-icon"><i class="fa-solid fa-microphone"></i></span>
            {#if recordingState === "ready"}
              <!-- svelte-ignore a11y_media_has_caption -->
              <audio controls preload="metadata" src={recordingUrl}></audio>
            {:else if recordingState === "loading"}
              <span class="player-note">Wczytywanie nagrania...</span>
            {:else if recordingState === "error"}
              <span class="player-note">Nie udało się wczytać nagrania.</span>
            {:else}
              <span class="player-note">Ta rozmowa nie ma nagrania.</span>
            {/if}
          </div>

          <div class="pane-scroll transcript-scroll">
            {#if selectedCall.transcript.length === 0}
              <p class="muted small transcript-empty">
                {selectedCall.status === "in_progress" ? "Rozmowa jeszcze trwa – transkrypcja pojawi się po jej zakończeniu." : "Brak transkrypcji."}
              </p>
            {:else}
              <div class="transcript">
                {#each selectedCall.transcript as turn}
                  <div class="turn" class:turn-user={turn.role === "user"}>
                    <span class="turn-role">{turn.role === "user" ? "Rozmówca" : "Asystent"}</span>
                    <p>{turn.text}</p>
                  </div>
                {/each}
              </div>
            {/if}
          </div>
        </section>

        {#if reservationsEnabled}
        <aside class="pane pane-summary">
          <div class="pane-title">
            <span><i class="fa-solid fa-clipboard-check"></i> Podsumowanie</span>
            {#if pendingIn(selectedCall) > 0}
              <span class="tag tag-pending">do potwierdzenia</span>
            {/if}
          </div>

          <div class="pane-scroll summary-scroll">
            {#each selectedCall.bookings as reservation (reservation.id)}
              {#if forms[reservation.id]}
                <OwnerOnly panel>
                  <div class="reservation-card" class:pending={reservation.status === "pending"}>
                    <div class="reservation-card-top">
                      <span class="eyebrow">Rezerwacja #{reservation.id}</span>
                      {#if reservation.status === "pending"}
                        <span class="tag tag-pending">czeka na potwierdzenie</span>
                      {:else}
                        <span class="tag tag-confirmed"><i class="fa-solid fa-check"></i> potwierdzona</span>
                      {/if}
                    </div>

                    {@render reservationFields(reservation.id)}

                    {#if savedKey === reservation.id}
                      <div class="form-success">
                        {reservation.status === "confirmed" ? "Zapisano – rezerwacja jest potwierdzona." : "Zapisano."}
                      </div>
                    {/if}

                    <div class="form-actions">
                      {#if reservation.status === "pending"}
                        <button
                          type="button"
                          class="btn-primary"
                          disabled={busyKey === reservation.id}
                          onclick={() => confirmReservation(reservation)}
                        >
                          <i class="fa-solid fa-check"></i>
                          {busyKey === reservation.id ? "Zapisywanie..." : "Potwierdź rezerwację"}
                        </button>
                        <button
                          type="button"
                          class="btn-secondary btn-danger"
                          disabled={busyKey === reservation.id}
                          onclick={() => rejectReservation(reservation)}
                        >
                          Odrzuć
                        </button>
                      {:else}
                        <button
                          type="button"
                          class="btn-secondary"
                          disabled={busyKey === reservation.id}
                          onclick={() => saveReservation(reservation)}
                        >
                          {busyKey === reservation.id ? "Zapisywanie..." : "Zapisz zmiany"}
                        </button>
                      {/if}
                    </div>
                  </div>
                </OwnerOnly>
              {/if}
            {/each}

            {#if forms.new}
              <div class="reservation-card">
                <div class="reservation-card-top">
                  <span class="eyebrow">Nowa rezerwacja z tej rozmowy</span>
                </div>
                {@render reservationFields("new")}
                <div class="form-actions">
                  <button type="button" class="btn-primary" disabled={busyKey === "new"} onclick={createReservation}>
                    {busyKey === "new" ? "Zapisywanie..." : "Dodaj rezerwację"}
                  </button>
                  <button type="button" class="btn-secondary" onclick={cancelNewReservation}>Anuluj</button>
                </div>
              </div>
            {:else}
              {#if selectedCall.bookings.length === 0}
                <div class="no-reservation">
                  <i class="fa-regular fa-calendar-xmark"></i>
                  <p>W tej rozmowie asystent nie przyjął rezerwacji.</p>
                </div>
              {/if}
              <OwnerOnly full>
                <button type="button" class="btn-dashed" onclick={startNewReservation} disabled={rooms.length === 0}>
                  <i class="fa-solid fa-plus"></i> Dodaj rezerwację z tej rozmowy
                </button>
              </OwnerOnly>
            {/if}
          </div>
        </aside>
        {/if}
      {/if}
    </div>
  {/if}
</div>

<style>
  .calls-page {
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
    margin-bottom: 20px;
    transition: color 0.2s;
  }

  .back-link:hover {
    color: var(--pink);
  }

  .muted {
    color: var(--text-500);
  }

  .small {
    font-size: 13px;
  }

  /* --- nagłówek z liczbami --- */

  .hero {
    position: relative;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 28px;
    flex-wrap: wrap;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 26px 30px;
    margin-bottom: 16px;
    overflow: hidden;
  }

  .hero-blob {
    position: absolute;
    top: -70px;
    left: -60px;
    width: 220px;
    height: 220px;
    border-radius: 50%;
    background: var(--pink);
    filter: blur(40px);
    opacity: 0.22;
    pointer-events: none;
  }

  .hero-text {
    position: relative;
  }

  .hero-text h1 {
    font-size: 32px;
    font-weight: 700;
    letter-spacing: -0.5px;
    margin-bottom: 4px;
  }

  .hero-text p {
    color: var(--text-500);
    font-size: 15px;
  }

  .kpis {
    position: relative;
    display: flex;
    flex-wrap: wrap;
  }

  .kpi {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 118px;
    padding: 6px 24px;
    border: none;
    border-left: 1px solid var(--border-soft);
    background: none;
    font-family: inherit;
    color: inherit;
    text-align: left;
  }

  .kpi:first-child {
    border-left: none;
  }

  .kpi-value {
    font-size: 30px;
    font-weight: 700;
    line-height: 1.1;
    letter-spacing: -0.5px;
    font-variant-numeric: tabular-nums;
  }

  .kpi-value small {
    font-size: 14px;
    font-weight: 600;
    color: var(--text-300);
    margin-left: 4px;
  }

  .kpi-label {
    font-size: 12.5px;
    color: var(--text-400);
  }

  .kpi-button {
    cursor: pointer;
    border-radius: 12px;
    border: 1px solid transparent;
    margin-left: 12px;
    padding: 8px 20px;
    transition: border-color 0.2s ease, background-color 0.2s ease;
  }

  .kpi-button:hover {
    border-color: var(--pink);
  }

  .kpi-alert {
    background: var(--pink-soft);
  }

  .kpi-alert .kpi-value {
    color: var(--pink);
  }

  .kpi-button.active {
    border-color: var(--pink);
    background: var(--pink-soft);
  }

  .kpi-label i {
    color: var(--pink);
    font-size: 10px;
    margin-left: 4px;
  }

  /* --- asystenci: kafelki jak na liście lokalizacji --- */

  .assistant-list {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    gap: 10px;
    margin-bottom: 20px;
  }

  .assistant-item {
    position: relative;
    display: flex;
    align-items: center;
    gap: 14px;
    min-height: 66px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    font: inherit;
    color: inherit;
    text-align: left;
    cursor: pointer;
    overflow: hidden;
    transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
  }

  .assistant-item:hover {
    transform: translateY(-3px);
    box-shadow: 0 6px 14px rgba(0, 0, 0, 0.06);
    border-color: var(--pink);
  }

  .assistant-item.active {
    border-color: var(--pink);
    background: var(--pink-soft);
    box-shadow: 0 6px 14px rgba(255, 82, 162, 0.14);
  }

  .item-blob {
    position: absolute;
    top: -20px;
    left: -20px;
    width: 70px;
    height: 70px;
    border-radius: 50%;
    background: var(--pink);
    filter: blur(18px);
    opacity: 0.25;
    pointer-events: none;
  }

  .item-icon {
    position: relative;
    z-index: 1;
    flex-shrink: 0;
    width: 38px;
    height: 38px;
    border-radius: 10px;
    background: rgba(255, 82, 162, 0.1);
    color: var(--pink);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 14px;
  }

  .item-text {
    position: relative;
    z-index: 1;
    display: flex;
    flex-direction: column;
    flex: 1;
    min-width: 0;
  }

  .item-text strong {
    font-size: 15px;
    font-weight: 600;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .item-text span {
    font-size: 12.5px;
    color: var(--text-500);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .item-pending {
    position: relative;
    z-index: 1;
    flex-shrink: 0;
    background: var(--pink);
    color: white;
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 700;
    white-space: nowrap;
  }

  /* --- obszar roboczy --- */

  .workspace {
    display: grid;
    grid-template-columns: 320px minmax(0, 1fr) 380px;
    height: max(560px, calc(100vh - 330px));
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    overflow: hidden;
  }

  .workspace.no-summary {
    grid-template-columns: 320px minmax(0, 1fr);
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

  .pane-summary {
    background: var(--surface-2);
  }

  .pane-title {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    padding: 16px 18px;
    font-size: 13px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-400);
    border-bottom: 1px solid var(--border-soft);
  }

  .pane-title i {
    color: var(--pink);
    margin-right: 4px;
  }

  .count-pill {
    background: var(--surface-3);
    color: var(--text-500);
    border-radius: 999px;
    padding: 1px 9px;
    font-size: 11px;
  }

  .pane-scroll {
    flex: 1;
    overflow-y: auto;
    min-height: 0;
    scrollbar-width: thin;
  }

  /* lista rozmów */

  .day-label {
    position: sticky;
    top: 0;
    z-index: 1;
    padding: 8px 18px;
    background: color-mix(in srgb, var(--surface) 92%, transparent);
    backdrop-filter: blur(6px);
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-250);
  }

  .call-row {
    position: relative;
    display: grid;
    grid-template-columns: 44px minmax(0, 1fr) auto;
    align-items: center;
    gap: 10px;
    width: 100%;
    background: none;
    border: none;
    border-bottom: 1px solid var(--border-soft);
    padding: 12px 18px;
    font-family: inherit;
    text-align: left;
    cursor: pointer;
    transition: background-color 0.15s ease;
  }

  .call-row:hover {
    background: var(--surface-2);
  }

  .call-row.selected {
    background: var(--pink-soft);
  }

  .call-row.selected::before {
    content: "";
    position: absolute;
    left: 0;
    top: 8px;
    bottom: 8px;
    width: 3px;
    border-radius: 0 3px 3px 0;
    background: var(--pink);
  }

  .call-time {
    font-size: 13px;
    font-weight: 700;
    color: var(--text-dark);
    font-variant-numeric: tabular-nums;
  }

  .call-main {
    display: flex;
    flex-direction: column;
    min-width: 0;
    line-height: 1.3;
  }

  .call-main strong {
    font-size: 13.5px;
    color: var(--text-dark);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .call-main span {
    font-size: 12px;
    color: var(--text-400);
    font-variant-numeric: tabular-nums;
  }

  .call-side {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 4px;
  }

  .call-duration {
    font-size: 12px;
    color: var(--text-400);
    font-variant-numeric: tabular-nums;
  }

  .call-icons {
    display: flex;
    align-items: center;
    gap: 6px;
    min-height: 10px;
  }

  .call-icons i {
    font-size: 10px;
    color: var(--text-200);
  }

  .dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
  }

  .dot-pending {
    background: var(--pink);
    box-shadow: 0 0 0 3px rgba(255, 82, 162, 0.2);
  }

  .dot-confirmed {
    background: #34c759;
  }

  .dot-live {
    background: var(--text-dark);
  }

  /* rozmowa */

  .conversation-head {
    display: flex;
    align-items: center;
    gap: 14px;
    flex-wrap: wrap;
    padding: 16px 22px;
    border-bottom: 1px solid var(--border-soft);
  }

  .mobile-back {
    display: none;
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-600);
    cursor: pointer;
  }

  .conversation-title {
    flex: 1;
    min-width: 160px;
  }

  .eyebrow {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
  }

  .conversation-title h2 {
    font-size: 20px;
    font-weight: 700;
    letter-spacing: -0.3px;
  }

  .meta-chips {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  .meta-chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--surface-3);
    border-radius: 999px;
    padding: 5px 11px;
    font-size: 12px;
    color: var(--text-600);
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
  }

  .meta-chip i {
    color: var(--pink);
    font-size: 10.5px;
  }

  .player {
    display: flex;
    align-items: center;
    gap: 12px;
    margin: 16px 22px 0;
    padding: 8px 12px 8px 8px;
    background: var(--surface-2);
    border: 1px solid var(--border-soft);
    border-radius: 999px;
  }

  .player-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 38px;
    height: 38px;
    border-radius: 50%;
    background: var(--pink);
    color: white;
    font-size: 14px;
    flex-shrink: 0;
  }

  .player-empty .player-icon {
    background: var(--surface-4);
    color: var(--text-300);
  }

  .player audio {
    flex: 1;
    min-width: 0;
    height: 38px;
  }

  .player-note {
    font-size: 13px;
    color: var(--text-400);
  }

  .transcript-scroll {
    padding: 20px 22px 24px;
  }

  .transcript-empty {
    text-align: center;
    padding-top: 30px;
  }

  .transcript {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  .turn {
    align-self: flex-start;
    max-width: 78%;
    background: var(--surface-3);
    border-radius: 16px 16px 16px 4px;
    padding: 10px 14px;
  }

  .turn-user {
    align-self: flex-end;
    background: var(--text-dark);
    border-radius: 16px 16px 4px 16px;
  }

  .turn-role {
    font-size: 10.5px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    color: var(--text-300);
  }

  .turn p {
    font-size: 14px;
    color: var(--text-dark);
    overflow-wrap: anywhere;
  }

  .turn-user p {
    color: var(--on-strong);
  }

  .turn-user .turn-role {
    color: var(--text-250);
  }

  /* podsumowanie */

  .summary-scroll {
    padding: 18px;
  }

  .tag {
    display: inline-flex;
    align-items: center;
    gap: 4px;
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 700;
    text-transform: none;
    letter-spacing: 0;
    white-space: nowrap;
  }

  .tag-pending {
    background: var(--pink);
    color: white;
  }

  .tag-confirmed {
    background: var(--green-soft);
    color: var(--green-text);
  }

  .reservation-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 16px;
    margin-bottom: 14px;
  }

  .reservation-card.pending {
    border-color: var(--pink);
    box-shadow: 0 8px 22px rgba(255, 82, 162, 0.12);
  }

  .reservation-card-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
    margin-bottom: 14px;
  }

  .form-field {
    margin-bottom: 12px;
  }

  .form-field label {
    display: block;
    font-size: 12px;
    font-weight: 600;
    color: var(--text-500);
    margin-bottom: 5px;
  }

  .field-input {
    width: 100%;
    padding: 10px 12px;
    border: 1px solid var(--border-strong);
    border-radius: 10px;
    font-size: 14px;
    font-family: inherit;
    background: var(--surface-2);
    transition: border-color 0.2s ease, background-color 0.2s ease;
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
    background: var(--surface);
    box-shadow: 0 0 0 3px rgba(255, 82, 162, 0.12);
  }

  .form-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin-top: 4px;
  }

  .btn-primary,
  .btn-secondary {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    border-radius: 10px;
    padding: 11px 18px;
    font-size: 14px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.2s ease, border-color 0.2s ease, color 0.2s ease;
  }

  .btn-primary {
    flex: 1;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-secondary {
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
  }

  .btn-secondary:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .btn-danger:hover:not(:disabled) {
    border-color: var(--pink-text);
    color: var(--pink-text);
  }

  .btn-primary:disabled,
  .btn-secondary:disabled,
  .btn-dashed:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .btn-dashed {
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    width: 100%;
    background: none;
    border: 1px dashed var(--border-gray);
    border-radius: 12px;
    padding: 14px;
    font-size: 13.5px;
    font-weight: 600;
    font-family: inherit;
    color: var(--text-500);
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
  }

  .btn-dashed:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .no-reservation {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    padding: 26px 12px;
    text-align: center;
    color: var(--text-400);
    font-size: 13.5px;
  }

  .no-reservation i {
    font-size: 24px;
    color: var(--text-100);
  }

  .form-error,
  .form-success {
    padding: 9px 12px;
    border-radius: 10px;
    font-size: 13px;
    margin-bottom: 12px;
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
  }

  .form-success {
    background: var(--green-soft);
    color: var(--green-text);
    border: 1px solid var(--green-border);
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    padding: 44px 24px;
    text-align: center;
    color: var(--text-400);
    font-size: 14px;
  }

  .empty-state > i {
    font-size: 26px;
    color: var(--text-100);
  }

  .empty-state strong {
    color: var(--text-dark);
    font-size: 16px;
  }

  .empty-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 64px;
    height: 64px;
    border-radius: 50%;
    background: var(--pink-soft);
    color: var(--pink);
    font-size: 24px;
    margin-bottom: 6px;
  }

  /* --- węższe ekrany --- */

  @media (max-width: 1250px) {
    .workspace {
      grid-template-columns: 290px minmax(0, 1fr);
      height: auto;
    }

    .pane-list {
      grid-row: 1 / span 2;
      max-height: 900px;
    }

    .pane-summary {
      grid-column: 2;
      border-left: 1px solid var(--border-soft);
      border-top: 1px solid var(--border-soft);
    }

    .transcript-scroll {
      max-height: 460px;
    }

    .pane-empty {
      min-height: 420px;
    }
  }

  @media (max-width: 800px) {
    .hero {
      padding: 22px 20px;
    }

    .hero-text h1 {
      font-size: 26px;
    }

    /* Liczby w siatce 2x2 zamiast paska, który na telefonie łamie się nierówno. */
    .kpis {
      display: grid;
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 8px;
      width: 100%;
    }

    .kpi {
      min-width: 0;
      padding: 10px 14px;
      border: 1px solid var(--border-soft);
      border-radius: 12px;
    }

    .kpi:first-child {
      border-left: 1px solid var(--border-soft);
    }

    .kpi-button {
      margin-left: 0;
    }

    .kpi-value {
      font-size: 24px;
    }

    /* Asystenci jako pasek przewijany w poziomie - nie spychają listy rozmów w dół. */
    .assistant-list {
      display: flex;
      gap: 8px;
      overflow-x: auto;
      scrollbar-width: none;
      margin: 0 -16px 14px;
      padding: 4px 16px;
    }

    .assistant-list::-webkit-scrollbar {
      display: none;
    }

    .assistant-item {
      flex: 0 0 auto;
      min-width: 210px;
      max-width: 82vw;
      min-height: 60px;
    }

    .workspace {
      grid-template-columns: minmax(0, 1fr);
      /* Po wybraniu rozmowy widok przewija się do tego miejsca - z zapasem na przyklejony nagłówek. */
      scroll-margin-top: 112px;
    }

    .pane-list {
      grid-row: auto;
      max-height: none;
    }

    .call-row {
      padding: 14px 16px;
    }

    .day-label,
    .pane-title {
      padding-left: 16px;
      padding-right: 16px;
    }

    .conversation-head {
      gap: 10px 12px;
      padding: 14px 16px;
    }

    .mobile-back {
      width: 40px;
      height: 40px;
    }

    .conversation-title {
      min-width: 0;
    }

    .meta-chips {
      flex: 1 1 100%;
    }

    .player {
      margin: 14px 16px 0;
    }

    .transcript-scroll {
      max-height: min(460px, 55dvh);
      padding: 16px;
    }

    .turn {
      max-width: 88%;
    }

    .summary-scroll {
      padding: 14px;
    }

    .field-input {
      padding: 12px;
    }

    .btn-primary,
    .btn-secondary {
      padding: 13px 16px;
    }

    /* Na telefonie po wybraniu rozmowy lista ustępuje miejsca szczegółom. */
    .workspace.has-selection .pane-list,
    .workspace:not(.has-selection) .pane-empty {
      display: none;
    }

    .pane-summary {
      grid-column: 1;
      border-left: none;
    }

    .pane + .pane {
      border-left: none;
    }

    .mobile-back {
      display: block;
    }
  }
</style>
