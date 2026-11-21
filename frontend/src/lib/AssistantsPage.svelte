<script>
  import { onDestroy } from "svelte";
  import { fade, slide } from "svelte/transition";
  import { API_BASE } from "./api.js";
  import ContextSheet from "./ContextSheet.svelte";

  let { onBack, onOpenTest, knowledgeEnabled = true, onOpenConfigurator, venue } = $props();

  // Asystent jest jeden na konto - liczba asystentów z konfiguratora przekłada się tylko na pulę minut.
  const MINUTES_PER_ASSISTANT = 500;
  // Jedyny dostępny głos.
  const VOICE_NAME = "Wojciech";

  let assistant = $state(null);
  let usage = $state(null);
  let loading = $state(true);
  let loadError = $state("");

  let integrations = $state(null);

  // Zakładki strony: "assistant" | "intro" | "context" | "stats"
  let activeTab = $state("assistant");

  // Na telefonie zakładki przewijają się w poziomie - aktywna ma być widoczna.
  let tabsEl = $state();

  $effect(() => {
    activeTab;
    const tab = tabsEl?.querySelector(".tab.active");
    if (tab && tabsEl.scrollWidth > tabsEl.clientWidth) {
      tabsEl.scrollTo({ left: tab.offsetLeft - tabsEl.offsetLeft - (tabsEl.clientWidth - tab.offsetWidth) / 2 });
    }
  });

  // --- szkic ustawień asystenta ---
  let phoneDraft = $state("");
  let greetingDraft = $state("");
  let traitsDraft = $state("");

  let togglingStatus = $state(false);
  let savingDetails = $state(false);
  let saveError = $state("");
  let savedFlash = $state(false);
  let savedFlashTimeout;

  // "idle" -> "connecting" -> "waiting" (połączony, czeka na asystenta) -> "live"
  let testCallState = $state("idle");
  let testCallError = $state("");
  let testRoom = null;
  let testAudioElements = [];

  let usagePercent = $derived(
    usage && usage.minutes_included > 0
      ? Math.min(100, Math.round((usage.minutes_used / usage.minutes_included) * 100))
      : 0,
  );
  let assistantCount = $derived(usage ? Math.max(1, Math.round(usage.minutes_included / MINUTES_PER_ASSISTANT)) : 1);
  // Pierścień zużycia minut w nagłówku (r = 34 w viewBox 80×80).
  const RING_RADIUS = 34;
  const RING_LENGTH = 2 * Math.PI * RING_RADIUS;

  let minutesLeft = $derived(usage ? Math.max(0, usage.minutes_included - usage.minutes_used) : 0);

  const integrationLabels = {
    livekit: "LiveKit (telefonia)",
    gemini: "Google Gemini (model językowy)",
    fish_audio: "Fish Audio (głos)",
    soniox: "Soniox (rozpoznawanie mowy)",
  };

  let missingIntegrations = $derived(
    integrations
      ? Object.keys(integrationLabels)
          .filter((key) => !integrations[key])
          .map((key) => integrationLabels[key])
      : [],
  );

  let hasUnsavedChanges = $derived(
    assistant
      ? phoneDraft !== (assistant.phone_number ?? "") ||
        greetingDraft !== assistant.greeting ||
        traitsDraft !== assistant.traits
      : false,
  );

  function resetDrafts() {
    if (!assistant) return;
    phoneDraft = assistant.phone_number ?? "";
    greetingDraft = assistant.greeting;
    traitsDraft = assistant.traits;
    saveError = "";
  }

  async function load() {
    loading = true;
    loadError = "";
    try {
      const [assistantRes, usageRes, integrationsRes, settingsRes] = await Promise.all([
        fetch(`${API_BASE}/api/assistant`, { credentials: "include" }),
        fetch(`${API_BASE}/api/usage/me`, { credentials: "include" }),
        fetch(`${API_BASE}/api/integrations`, { credentials: "include" }),
        fetch(`${API_BASE}/api/call-settings`, { credentials: "include" }),
      ]);

      if (assistantRes.ok) {
        assistant = await assistantRes.json();
        resetDrafts();
      } else {
        loadError = "Nie udało się wczytać asystenta. Odśwież stronę.";
      }
      if (usageRes.ok) usage = await usageRes.json();
      if (integrationsRes.ok) integrations = await integrationsRes.json();
      if (settingsRes.ok) applySettings(await settingsRes.json());
    } catch {
      loadError = "Nie udało się połączyć z serwerem.";
    } finally {
      loading = false;
    }
  }

  load();

  async function patchAssistant(payload) {
    const res = await fetch(`${API_BASE}/api/assistant`, {
      method: "PATCH",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    if (!res.ok) throw new Error(await errorMessage(res));
    assistant = await res.json();
    return assistant;
  }

  async function errorMessage(res) {
    const body = await res.json().catch(() => null);
    if (typeof body?.detail === "string") return body.detail;
    if (res.status === 422) {
      return "Sprawdź pola formularza. Numer telefonu podaj w formacie międzynarodowym, np. +48221234567.";
    }
    return "Nie udało się zapisać zmian. Spróbuj ponownie.";
  }

  async function toggleEnabled() {
    if (!assistant || togglingStatus) return;
    togglingStatus = true;
    saveError = "";
    try {
      await patchAssistant({ status: assistant.status === "offline" ? "active" : "offline" });
    } catch (error) {
      // TypeError = brak połączenia; pozostałe błędy niosą komunikat z API.
      saveError = error instanceof TypeError ? "Nie udało się połączyć z serwerem." : error.message;
    } finally {
      togglingStatus = false;
    }
  }

  async function saveDetails() {
    if (!assistant || !hasUnsavedChanges) return;
    savingDetails = true;
    saveError = "";
    savedFlash = false;
    clearTimeout(savedFlashTimeout);

    try {
      await patchAssistant({
        phone_number: phoneDraft.trim() || null,
        greeting: greetingDraft,
        traits: traitsDraft,
      });
      resetDrafts();
      savedFlash = true;
      savedFlashTimeout = setTimeout(() => (savedFlash = false), 2500);
    } catch (error) {
      saveError = error instanceof TypeError ? "Nie udało się połączyć z serwerem." : error.message;
    } finally {
      savingDetails = false;
    }
  }

  // ---------------------------------------------------------------------
  // Rozmowy na żywo
  // ---------------------------------------------------------------------

  const LIVE_POLL_MS = 4000;

  let liveCalls = $state([]);
  let liveLoaded = $state(false);
  let liveError = $state("");
  let openLiveId = $state(null);
  let now = $state(Date.now());
  let livePollTimeout;
  let liveRequest = 0;
  let destroyed = false;

  // Stan asystenta w nagłówku: wyłączony / czeka na połączenia / na rozmowie.
  let heroState = $derived(
    assistant?.status === "offline" ? "offline" : liveCalls.length ? "in-call" : "active",
  );
  let heroLabel = $derived(
    heroState === "offline"
      ? "Wyłączony"
      : heroState === "in-call"
        ? `Na rozmowie · ${liveCalls.length}`
        : "Aktywny · czeka na połączenia",
  );

  let openLive = $derived(liveCalls.find((call) => call.id === openLiveId) ?? null);

  async function loadLiveCalls() {
    clearTimeout(livePollTimeout);
    const request = ++liveRequest;
    try {
      const res = await fetch(`${API_BASE}/api/calls/live`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      if (request !== liveRequest) return;
      liveCalls = data;
      liveError = "";
      // Zakończona rozmowa znika z listy - wtedy pokazujemy pierwszą z trwających.
      if (!data.some((call) => call.id === openLiveId)) openLiveId = data[0]?.id ?? null;
    } catch {
      if (request === liveRequest) liveError = "Nie udało się odświeżyć rozmów na żywo.";
    } finally {
      if (request === liveRequest) {
        liveLoaded = true;
        scheduleLivePoll();
      }
    }
  }

  function scheduleLivePoll() {
    clearTimeout(livePollTimeout);
    // Karta w tle nie odpytuje serwera - wznawiamy po powrocie (visibilitychange).
    if (destroyed || document.hidden) return;
    livePollTimeout = setTimeout(loadLiveCalls, LIVE_POLL_MS);
  }

  function onVisibilityChange() {
    if (!document.hidden) loadLiveCalls();
  }

  document.addEventListener("visibilitychange", onVisibilityChange);
  const clock = setInterval(() => (now = Date.now()), 1000);
  loadLiveCalls();

  function elapsed(startedAt) {
    const seconds = Math.max(0, Math.floor((now - new Date(startedAt).getTime()) / 1000));
    const minutes = Math.floor(seconds / 60);
    return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
  }

  function startedLabel(startedAt) {
    return new Date(startedAt).toLocaleTimeString("pl-PL", { hour: "2-digit", minute: "2-digit" });
  }

  function callerLabel(call) {
    if (call.is_test) return "Rozmowa próbna";
    return call.caller_number ?? "Numer zastrzeżony";
  }

  function lastLine(call) {
    const turn = call.transcript.at(-1);
    if (!turn) return "Asystent odbiera połączenie...";
    return `${turn.role === "user" ? "Rozmówca" : "Asystent"}: ${turn.text}`;
  }

  // Podgląd przewija się do najnowszej wypowiedzi, o ile użytkownik był przy jego końcu.
  let transcriptEl = $state();

  $effect(() => {
    openLive?.transcript.length;
    const el = transcriptEl;
    if (!el) return;
    if (el.scrollHeight - el.scrollTop - el.clientHeight < 120) {
      queueMicrotask(() => el.scrollTo({ top: el.scrollHeight }));
    }
  });

  // ---------------------------------------------------------------------
  // Początek rozmowy i przekierowanie (ustawienia wspólne)
  // ---------------------------------------------------------------------

  const INTRO_MAX = 500;
  const PHONE_PATTERN = /^\+[1-9]\d{6,14}$/;

  let settings = $state(null);
  let introDraft = $state("");
  let handoffDraft = $state("");
  let savingSettings = $state(false);
  let settingsError = $state("");
  let settingsSaved = $state(false);

  function applySettings(data) {
    settings = data;
    introDraft = data.call_intro;
    handoffDraft = data.handoff_number ?? "";
  }

  let settingsDirty = $derived(
    settings
      ? introDraft.trim() !== settings.call_intro || handoffDraft.trim() !== (settings.handoff_number ?? "")
      : false,
  );

  // Miękkie ostrzeżenia - nie blokują zapisu, ale pilnują, żeby rozmówca wiedział, z kim rozmawia.
  let introWarnings = $derived.by(() => {
    const text = introDraft.toLowerCase();
    const warnings = [];
    if (!/nagryw/.test(text)) warnings.push("Tekst nie informuje, że rozmowa jest nagrywana.");
    if (!/\b(ai|sztuczn|wirtualn)/.test(text)) warnings.push("Tekst nie informuje, że rozmówca rozmawia z wirtualnym asystentem.");
    return warnings;
  });

  let handoffInvalid = $derived(handoffDraft.trim() !== "" && !PHONE_PATTERN.test(handoffDraft.trim()));

  async function saveSettings() {
    settingsError = "";
    settingsSaved = false;
    if (!introDraft.trim()) {
      settingsError = "Początek rozmowy nie może być pusty.";
      return;
    }
    if (handoffInvalid) {
      settingsError = "Numer przekierowania podaj w formacie międzynarodowym, np. +48221234567.";
      return;
    }

    savingSettings = true;
    try {
      const res = await fetch(`${API_BASE}/api/call-settings`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ call_intro: introDraft.trim(), handoff_number: handoffDraft.trim() || null }),
      });
      if (!res.ok) {
        settingsError = await errorMessage(res);
        return;
      }
      applySettings(await res.json());
      settingsSaved = true;
      setTimeout(() => (settingsSaved = false), 2500);
    } catch {
      settingsError = "Nie udało się połączyć z serwerem.";
    } finally {
      savingSettings = false;
    }
  }

  // Tak zabrzmi pierwsze zdanie wybranego asystenta.
  let openingPreview = $derived(
    `${introDraft.trim()} ${assistant?.greeting?.trim() || "W czym mogę pomóc?"}`.trim(),
  );

  let configOpeningPreview = $derived(
    `${(settings?.call_intro ?? "").trim()} ${greetingDraft.trim() || "W czym mogę pomóc?"}`.trim(),
  );

  // ---------------------------------------------------------------------
  // Statystyki rozmów
  // ---------------------------------------------------------------------

  const PERIODS = [
    { days: 7, label: "7 dni" },
    { days: 30, label: "30 dni" },
    { days: 90, label: "90 dni" },
    { days: 0, label: "Cały czas" },
  ];

  // Kolory wyników - paleta sprawdzona walidatorem (rozróżnialna także przy zaburzeniach widzenia barw).
  const OUTCOMES = [
    { key: "booked", label: "Zakończone sukcesem", hint: "Asystent przyjął rezerwację", color: "#FF52A2" },
    { key: "handoff", label: "Przekierowane na człowieka", hint: "Rozmówca poprosił o człowieka", color: "#7C5CFC" },
    { key: "info", label: "Pytania niezwiązane z rezerwacją", hint: "Informacje zamiast rezerwacji", color: "#22B8CF" },
    { key: "failed", label: "Nieudane", hint: "Bez rezerwacji mimo takiego zamiaru", color: "#E8590C" },
  ];

  let statsDays = $state(30);
  let stats = $state(null);
  let statsLoading = $state(false);
  let statsError = $state("");
  let statsRequest = 0;

  async function loadStats(days) {
    const request = ++statsRequest;
    statsLoading = true;
    statsError = "";
    try {
      const params = new URLSearchParams({ days: String(days), tz_offset: String(new Date().getTimezoneOffset()) });
      const res = await fetch(`${API_BASE}/api/calls/stats?${params}`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      if (request === statsRequest) stats = data;
    } catch {
      if (request === statsRequest) statsError = "Nie udało się pobrać statystyk.";
    } finally {
      if (request === statsRequest) statsLoading = false;
    }
  }

  $effect(() => {
    if (activeTab !== "stats") return;
    loadStats(statsDays);
  });

  function percent(count, total) {
    return total > 0 ? Math.round((count / total) * 100) : 0;
  }

  function formatDuration(seconds) {
    const minutes = Math.floor(seconds / 60);
    return `${minutes}:${String(seconds % 60).padStart(2, "0")}`;
  }

  function hourLabel(hour) {
    return `${String(hour).padStart(2, "0")}:00`;
  }

  let hourMax = $derived(stats ? Math.max(...stats.by_hour) : 0);
  let peakHour = $derived(stats && hourMax > 0 ? stats.by_hour.indexOf(hourMax) : null);
  let topicMax = $derived(stats?.top_topics.length ? stats.top_topics[0].count : 0);
  let reasonMax = $derived(stats?.failure_reasons.length ? stats.failure_reasons[0].count : 0);
  let outcomeSegments = $derived(
    stats ? OUTCOMES.map((outcome) => ({ ...outcome, count: stats[outcome.key] })).filter((o) => o.count > 0) : [],
  );

  // ---------------------------------------------------------------------
  // Rozmowa próbna (LiveKit)
  // ---------------------------------------------------------------------

  function cleanupTestCall() {
    testAudioElements.forEach((element) => element.remove());
    testAudioElements = [];
    testRoom = null;
    testCallState = "idle";
  }

  function endTestCall() {
    // Disconnected wywoła cleanupTestCall; gdy połączenie jeszcze się nie zawiązało, sprzątamy sami.
    if (testRoom) testRoom.disconnect();
    else cleanupTestCall();
  }

  async function startTestCall() {
    if (!assistant) return;
    if (testCallState !== "idle") {
      endTestCall();
      return;
    }

    testCallError = "";
    testCallState = "connecting";
    try {
      const res = await fetch(`${API_BASE}/api/assistant/test-call`, {
        method: "POST",
        credentials: "include",
      });
      if (!res.ok) throw new Error(await errorMessage(res));
      const { url, token } = await res.json();
      // Rozmowa próbna też pojawi się w podglądzie na żywo - odświeżamy go od razu.
      setTimeout(loadLiveCalls, 1500);

      // Biblioteka jest ciężka i potrzebna tylko tutaj, więc ładujemy ją dopiero przy rozmowie.
      const { Room, RoomEvent, Track } = await import("livekit-client");
      const room = new Room();
      testRoom = room;

      room.on(RoomEvent.TrackSubscribed, (track) => {
        if (track.kind !== Track.Kind.Audio) return;
        const element = track.attach();
        document.body.appendChild(element);
        testAudioElements.push(element);
      });
      room.on(RoomEvent.ParticipantConnected, (participant) => {
        if (participant.isAgent) testCallState = "live";
      });
      room.on(RoomEvent.Disconnected, cleanupTestCall);

      await room.connect(url, token);
      await room.localParticipant.setMicrophoneEnabled(true);
      testCallState = [...room.remoteParticipants.values()].some((p) => p.isAgent) ? "live" : "waiting";
    } catch (error) {
      testCallError =
        error?.name === "NotAllowedError"
          ? "Brak zgody na użycie mikrofonu. Zezwól na niego w ustawieniach przeglądarki."
          : (error?.message ?? "Nie udało się rozpocząć rozmowy próbnej.");
      if (testRoom) testRoom.disconnect();
      else cleanupTestCall();
    }
  }

  onDestroy(() => {
    destroyed = true;
    clearTimeout(savedFlashTimeout);
    clearTimeout(livePollTimeout);
    clearInterval(clock);
    document.removeEventListener("visibilitychange", onVisibilityChange);
    if (testRoom) testRoom.disconnect();
  });
</script>

{#snippet rankedBars(items, max, tone)}
  <ol class="ranked">
    {#each items as item (item.key)}
      <li>
        <div class="ranked-head">
          <span class="ranked-label">{item.label}</span>
          <span class="ranked-count">{item.count}</span>
        </div>
        <div class="ranked-track">
          <div class="ranked-fill {tone}" style={`width:${max ? Math.max(4, (item.count / max) * 100) : 0}%`}></div>
        </div>
        {#if item.example}
          <p class="ranked-example">„{item.example}”</p>
        {/if}
      </li>
    {/each}
  </ol>
{/snippet}

<div class="assistants-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <header class="hero">
    <div class="hero-bg" aria-hidden="true">
      <span class="orb orb-1"></span>
      <span class="orb orb-2"></span>
      <span class="orb orb-3"></span>
      <span class="hero-grid"></span>
    </div>

    <div class="hero-main">
      <div class="hero-avatar {heroState}" aria-hidden="true">
        <span class="avatar-ring"></span>
        <span class="avatar-ring ring-2"></span>
        <span class="avatar-core"><i class="fa-solid fa-headset"></i></span>
      </div>

      <div class="hero-text">
        <span class="hero-chip"><span class="chip-dot {heroState}"></span>{heroLabel}</span>
        <h1>Wirtualny <span class="gradient-text">asystent</span></h1>
        <p>Ustaw numer, powitanie i zasady rozmowy, śledź rozmowy na żywo i sprawdzaj, jak asystent sobie radzi.</p>

        <div class="wave" class:active={heroState === "in-call"} aria-hidden="true">
          {#each Array(16) as _, index (index)}
            <span style="--i: {index}"></span>
          {/each}
        </div>

        <ul class="hero-facts">
          <li><i class="fa-solid fa-volume-high"></i> Głos: <strong>{VOICE_NAME}</strong></li>
          <li>
            <i class="fa-solid fa-phone"></i>
            <strong>{assistant?.phone_number ?? "Brak numeru"}</strong>
          </li>
          <li><i class="fa-solid fa-signal"></i> Rozmowy teraz: <strong>{liveCalls.length}</strong></li>
        </ul>
      </div>
    </div>

    <div class="hero-side">
      {#if usage}
        <div class="usage-card" title="Wykorzystanie minut w abonamencie">
          <svg class="usage-ring" viewBox="0 0 80 80" aria-hidden="true">
            <defs>
              <linearGradient id="usage-gradient" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0%" stop-color="#ff52a2" />
                <stop offset="100%" stop-color="#b44dff" />
              </linearGradient>
            </defs>
            <circle class="ring-track" cx="40" cy="40" r={RING_RADIUS} />
            <circle
              class="ring-fill"
              cx="40"
              cy="40"
              r={RING_RADIUS}
              stroke-dasharray={RING_LENGTH}
              stroke-dashoffset={RING_LENGTH * (1 - usagePercent / 100)}
            />
          </svg>
          <span class="ring-label">{usagePercent}%</span>
          <div class="usage-text">
            <span class="usage-value">{usage.minutes_used}<small> / {usage.minutes_included} min</small></span>
            <span class="usage-note">Pula: {assistantCount} × {MINUTES_PER_ASSISTANT} min</span>
            <span class="usage-left">Zostało {minutesLeft} min</span>
          </div>
        </div>
      {/if}
      {#if onOpenConfigurator}
        <button class="btn-glass" onclick={onOpenConfigurator}>
          <i class="fa-solid fa-sliders"></i> Zmień pulę minut
        </button>
      {/if}
    </div>
  </header>

  {#if missingIntegrations.length}
    <div class="integration-notice">
      <i class="fa-solid fa-plug-circle-exclamation"></i>
      <span>
        Asystent nie odbiera jeszcze połączeń. Brakuje konfiguracji: {missingIntegrations.join(", ")}.
      </span>
    </div>
  {/if}

  <!-- ============================ ROZMOWY NA ŻYWO ============================ -->
  <section class="live" class:has-calls={liveCalls.length > 0} aria-live="polite">
    <div class="live-head">
      <h2>
        <span class="live-dot" class:on={liveCalls.length > 0} aria-hidden="true"></span>
        Rozmowy na żywo
        {#if liveCalls.length}<span class="live-count">{liveCalls.length}</span>{/if}
      </h2>
      <span class="live-note">
        {#if liveError}
          <i class="fa-solid fa-triangle-exclamation"></i> {liveError}
        {:else}
          Odświeżane co kilka sekund
        {/if}
      </span>
    </div>

    {#if !liveLoaded}
      <p class="muted small">Sprawdzanie trwających rozmów...</p>
    {:else if liveCalls.length === 0}
      <div class="live-empty" in:fade={{ duration: 150 }}>
        <i class="fa-solid fa-phone-volume"></i>
        <p>
          Asystent nie prowadzi teraz żadnej rozmowy. Gdy ktoś zadzwoni, zobaczysz tu przebieg rozmowy na bieżąco.
        </p>
      </div>
    {:else}
      <div class="live-layout">
        <ul class="live-list">
          {#each liveCalls as call (call.id)}
            <li transition:slide={{ duration: 180 }}>
              <button
                type="button"
                class="live-item"
                class:open={call.id === openLiveId}
                onclick={() => (openLiveId = call.id)}
              >
                <span class="live-icon"><i class="fa-solid {call.is_test ? 'fa-flask' : 'fa-phone'}"></i></span>
                <span class="live-text">
                  <strong>{callerLabel(call)}</strong>
                  <span class="live-last">{lastLine(call)}</span>
                </span>
                <span class="live-time">
                  <span class="live-timer">{elapsed(call.started_at)}</span>
                  <span class="live-started">od {startedLabel(call.started_at)}</span>
                </span>
              </button>
            </li>
          {/each}
        </ul>

        {#if openLive}
          <div class="live-transcript">
            <div class="live-transcript-head">
              <strong>{callerLabel(openLive)}</strong>
              <span class="live-timer">{elapsed(openLive.started_at)}</span>
            </div>
            <div class="live-turns" bind:this={transcriptEl}>
              {#each openLive.transcript as turn, index (index)}
                <div class="turn {turn.role === 'user' ? 'turn-user' : 'turn-assistant'}" in:fade={{ duration: 200 }}>
                  <span class="turn-role">{turn.role === "user" ? "Rozmówca" : "Asystent"}</span>
                  <p>{turn.text}</p>
                </div>
              {:else}
                <p class="muted small">Asystent odbiera połączenie...</p>
              {/each}
              <div class="typing" aria-hidden="true"><span></span><span></span><span></span></div>
            </div>
          </div>
        {/if}
      </div>
    {/if}
  </section>

  <div class="tabs" role="tablist" bind:this={tabsEl}>
    <button type="button" class="tab" class:active={activeTab === "assistant"} role="tab" aria-selected={activeTab === "assistant"} onclick={() => (activeTab = "assistant")}>
      <i class="fa-solid fa-headset"></i> Asystent
    </button>
    <button type="button" class="tab" class:active={activeTab === "intro"} role="tab" aria-selected={activeTab === "intro"} onclick={() => (activeTab = "intro")}>
      <i class="fa-solid fa-microphone-lines"></i> Początek rozmowy
    </button>
    {#if knowledgeEnabled}
    <button type="button" class="tab" class:active={activeTab === "context"} role="tab" aria-selected={activeTab === "context"} onclick={() => (activeTab = "context")}>
      <i class="fa-solid fa-book"></i> Baza wiedzy
    </button>
    {/if}
    <button type="button" class="tab" class:active={activeTab === "stats"} role="tab" aria-selected={activeTab === "stats"} onclick={() => (activeTab = "stats")}>
      <i class="fa-solid fa-chart-column"></i> Statystyki
    </button>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>

  {:else if activeTab === "assistant"}
    <!-- ============================ ASYSTENT ============================ -->
    {#if assistant}
      <section class="detail">
        <div class="detail-head">
          <div class="detail-title">
            <span class="eyebrow">Twój asystent</span>
            <h2>Wirtualny asystent</h2>
            <span class="status-badge {assistant.status === 'offline' ? 'status-offline' : liveCalls.length ? 'status-in-call' : 'status-active'}">
              <span class="status-dot"></span>
              {#if assistant.status === "offline"}
                Wyłączony - nie odbiera połączeń
              {:else if liveCalls.length}
                Na rozmowie ({liveCalls.length})
              {:else}
                Aktywny - czeka na połączenia
              {/if}
            </span>
          </div>

          <div class="detail-head-actions">
            <button
              class="btn-outline"
              class:btn-live={testCallState === "live" || testCallState === "waiting"}
              onclick={startTestCall}
              disabled={testCallState === "connecting"}
            >
              {#if testCallState === "idle"}
                <i class="fa-solid fa-phone"></i> Rozmowa próbna
              {:else if testCallState === "connecting"}
                <i class="fa-solid fa-circle-notch fa-spin"></i> Łączenie...
              {:else if testCallState === "waiting"}
                <i class="fa-solid fa-phone-slash"></i> Czekam na asystenta... (zakończ)
              {:else}
                <i class="fa-solid fa-phone-slash"></i> Zakończ rozmowę
              {/if}
            </button>
            <button class="btn-outline" onclick={onOpenTest}>
              <i class="fa-solid fa-flask"></i> Test bez telefonu
            </button>
            <label class="power" title="Włącz lub wyłącz asystenta">
              <span>{assistant.status === "offline" ? "Wyłączony" : "Włączony"}</span>
              <span class="toggle-switch">
                <input type="checkbox" checked={assistant.status !== "offline"} disabled={togglingStatus} onchange={toggleEnabled} />
                <span class="toggle-track"><span class="toggle-thumb"></span></span>
              </span>
            </label>
          </div>
        </div>

        {#if testCallError}<div class="form-error">{testCallError}</div>{/if}
        {#if testCallState === "waiting"}
          <p class="hint">
            Asystent nie dołącza? Sprawdź, czy działa worker: <code>uv run python -m app.voice.agent dev</code>
          </p>
        {/if}

        <div class="config-grid">
          <div class="panel">
            <h3><i class="fa-solid fa-phone"></i> Numer telefonu</h3>
            <div class="field">
              <label for="phone-input">Numer, pod którym asystent odbiera</label>
              <input id="phone-input" class="input" type="tel" placeholder="+48221234567" bind:value={phoneDraft} />
              <p class="hint">
                Asystent odbiera wiele rozmów naraz - wszystkie liczą się do wspólnej puli minut. Zostaw puste, jeśli
                jeszcze nie masz numeru.
              </p>
            </div>
          </div>

          <div class="panel voice-panel">
            <h3><i class="fa-solid fa-volume-high"></i> Głos</h3>
            <div class="voice-card">
              <span class="voice-avatar" aria-hidden="true"><i class="fa-solid fa-user-tie"></i></span>
              <span class="voice-text">
                <strong>{VOICE_NAME}</strong>
                <span>Męski głos, język polski</span>
              </span>
              <span class="voice-badge"><i class="fa-solid fa-check"></i> W użyciu</span>
            </div>
            <p class="hint">Na razie dostępny jest jeden głos. Kolejne pojawią się tutaj do wyboru.</p>
          </div>

          <div class="panel panel-wide">
            <h3><i class="fa-solid fa-comment-dots"></i> Powitanie</h3>
            <div class="field">
              <label for="greeting-input">Własne powitanie asystenta</label>
              <textarea
                id="greeting-input"
                class="input"
                rows="2"
                maxlength="500"
                placeholder="W czym mogę pomóc?"
                bind:value={greetingDraft}
              ></textarea>
              <p class="hint">Dodawane po wspólnym początku rozmowy. Puste pole oznacza „W czym mogę pomóc?”.</p>
            </div>
            <div class="preview">
              <span class="preview-label">Rozmówca usłyszy</span>
              <p>{configOpeningPreview}</p>
              <button type="button" class="link-btn" onclick={() => (activeTab = "intro")}>
                Zmień wspólny początek rozmowy <i class="fa-solid fa-arrow-right"></i>
              </button>
            </div>
          </div>

          <div class="panel panel-wide">
            <h3><i class="fa-solid fa-sliders"></i> Osobowość i zasady</h3>
            <div class="field">
              <label for="traits-input">Cechy szczególne</label>
              <textarea id="traits-input" class="input" rows="5" maxlength="2000" bind:value={traitsDraft}></textarea>
              <p class="hint">Styl rozmowy i zasady, np. „Nie negocjuje cen – kieruje takie pytania do właściciela”.</p>
            </div>
          </div>
        </div>

        {#if saveError}
          <div class="form-error">{saveError}</div>
        {/if}

        <div class="save-bar" class:dirty={hasUnsavedChanges}>
          <span class="save-state">
            {#if savedFlash}
              <i class="fa-solid fa-circle-check ok"></i> Zapisano zmiany
            {:else if hasUnsavedChanges}
              <i class="fa-solid fa-circle dirty-dot"></i> Masz niezapisane zmiany
            {:else}
              Wszystkie zmiany zapisane
            {/if}
          </span>
          <div class="save-actions">
            {#if hasUnsavedChanges}
              <button class="btn-outline" onclick={resetDrafts} disabled={savingDetails}>Odrzuć</button>
            {/if}
            <button class="btn-primary" onclick={saveDetails} disabled={!hasUnsavedChanges || savingDetails}>
              {savingDetails ? "Zapisywanie..." : "Zapisz zmiany"}
            </button>
          </div>
        </div>
      </section>
    {:else}
      <div class="empty-state">
        <i class="fa-solid fa-headset"></i>
        <p>{loadError || "Nie udało się wczytać asystenta. Odśwież stronę."}</p>
      </div>
    {/if}

  {:else if activeTab === "intro"}
    <!-- ============================ POCZĄTEK ROZMOWY ============================ -->
    <div class="intro-layout">
      <section class="panel intro-panel">
        <h3><i class="fa-solid fa-microphone-lines"></i> Wspólny początek rozmowy</h3>
        <p class="lead">
          Asystent zaczyna każdą rozmowę od tego tekstu. Rozmówca powinien od razu usłyszeć, że rozmawia
          z wirtualnym asystentem i że rozmowa jest nagrywana.
        </p>

        <div class="field">
          <label for="intro-input">Tekst początku rozmowy</label>
          <textarea id="intro-input" class="input" rows="4" maxlength={INTRO_MAX} bind:value={introDraft}></textarea>
          <div class="field-foot">
            <span class="hint">{introDraft.length} / {INTRO_MAX} znaków</span>
            {#if settings && introDraft.trim() !== settings.default_call_intro}
              <button type="button" class="link-btn" onclick={() => (introDraft = settings.default_call_intro)}>
                <i class="fa-solid fa-rotate-left"></i> Przywróć tekst domyślny
              </button>
            {/if}
          </div>
        </div>

        {#each introWarnings as warning}
          <div class="warning"><i class="fa-solid fa-triangle-exclamation"></i> {warning}</div>
        {/each}

        <div class="field">
          <label for="handoff-input">Przekierowanie do człowieka (opcjonalnie)</label>
          <input
            id="handoff-input"
            class="input"
            class:invalid={handoffInvalid}
            type="tel"
            placeholder="+48221234567"
            bind:value={handoffDraft}
          />
          <p class="hint">
            Gdy rozmówca poprosi o człowieka, asystent przekieruje rozmowę na ten numer. Bez numeru powie, że nie może
            połączyć, i podpowie kontakt z obiektem. Obie sytuacje trafiają do statystyk jako „przekierowane”.
          </p>
          {#if handoffInvalid}<p class="field-error">Użyj formatu międzynarodowego, np. +48221234567.</p>{/if}
        </div>

        {#if settingsError}<div class="form-error">{settingsError}</div>{/if}

        <div class="form-actions">
          <button class="btn-primary" onclick={saveSettings} disabled={!settingsDirty || savingSettings}>
            {savingSettings ? "Zapisywanie..." : "Zapisz"}
          </button>
          {#if settingsSaved}<span class="saved-note"><i class="fa-solid fa-circle-check"></i> Zapisano</span>{/if}
        </div>
      </section>

      <aside class="panel preview-panel">
        <h3><i class="fa-solid fa-play"></i> Podgląd</h3>
        <p class="hint">Tak zabrzmi pierwsze zdanie asystenta:</p>
        <div class="bubble">
          <span class="bubble-role"><i class="fa-solid fa-headset"></i> Asystent</span>
          <p>{openingPreview}</p>
        </div>
        <p class="hint">Własne powitanie ustawisz w zakładce „Asystent”.</p>
      </aside>
    </div>

  {:else if activeTab === "stats"}
    <!-- ============================ STATYSTYKI ============================ -->
    <div class="filters">
      <div class="filter-group">
        <span class="filter-label">Okres</span>
        <div class="chip-row" role="group" aria-label="Okres">
        {#each PERIODS as period (period.days)}
          <button type="button" class="chip" class:active={statsDays === period.days} onclick={() => (statsDays = period.days)}>
            {period.label}
          </button>
        {/each}
        </div>
      </div>
    </div>

    {#if statsError}
      <div class="form-error">{statsError}</div>
    {:else if !stats}
      <p class="muted">Ładowanie statystyk...</p>
    {:else if stats.total === 0}
      <div class="empty-state">
        <i class="fa-solid fa-chart-column"></i>
        <p>Brak rozmów w wybranym okresie. Statystyki pojawią się po pierwszych rozmowach asystenta.</p>
      </div>
    {:else}
      <div class="stats" class:loading={statsLoading}>
        {#key stats}
        <div class="kpis">
          <div class="kpi">
            <span class="kpi-value">{stats.total}</span>
            <span class="kpi-label">rozmów</span>
            <span class="kpi-sub">śr. {formatDuration(stats.avg_duration_seconds)} min</span>
          </div>
          {#each OUTCOMES as outcome (outcome.key)}
            <div class="kpi">
              <span class="kpi-value">{stats[outcome.key]}</span>
              <span class="kpi-label"><span class="swatch" style={`background:${outcome.color}`}></span>{outcome.label}</span>
              <span class="kpi-sub">{percent(stats[outcome.key], stats.total)}% rozmów</span>
            </div>
          {/each}
        </div>

        <div class="card">
          <div class="card-head">
            <h3>Wyniki rozmów</h3>
            <span class="card-note">{stats.total} rozmów</span>
          </div>
          <div class="stacked" role="img" aria-label={`Wyniki rozmów: ${OUTCOMES.map((o) => `${o.label} ${stats[o.key]}`).join(", ")}`}>
            {#each outcomeSegments as segment (segment.key)}
              <div
                class="stacked-segment"
                style={`flex:${segment.count};background:${segment.color}`}
                title={`${segment.label}: ${segment.count} (${percent(segment.count, stats.total)}%)`}
              >
                {#if percent(segment.count, stats.total) >= 8}<span>{percent(segment.count, stats.total)}%</span>{/if}
              </div>
            {/each}
          </div>
        </div>

        <div class="card">
            <div class="card-head">
              <h3>Godziny szczytu</h3>
              {#if peakHour !== null}
                <span class="card-note">Najwięcej: {hourLabel(peakHour)}–{hourLabel((peakHour + 1) % 24)} ({hourMax})</span>
              {/if}
            </div>
            <div class="hours" role="img" aria-label={`Liczba rozmów według godzin. Szczyt: ${peakHour !== null ? hourLabel(peakHour) : "brak"}`}>
              {#each stats.by_hour as count, hour}
                <div class="hour" class:peak={hour === peakHour} title={`${hourLabel(hour)}: ${count} rozmów`}>
                  <span class="hour-tip">{hourLabel(hour)} · {count}</span>
                  <span class="hour-bar" style={`height:${hourMax ? (count / hourMax) * 100 : 0}%`}></span>
                  <span class="hour-tick">{hour % 3 === 0 ? hour : ""}</span>
                </div>
              {/each}
            </div>
            <details class="table-view">
              <summary>Pokaż dane w tabeli</summary>
              <table>
                <thead><tr><th>Godzina</th><th>Rozmowy</th></tr></thead>
                <tbody>
                  {#each stats.by_hour as count, hour}
                    {#if count > 0}<tr><td>{hourLabel(hour)}</td><td>{count}</td></tr>{/if}
                  {/each}
                </tbody>
              </table>
            </details>
        </div>

        <div class="two-col">
          <div class="card">
            <div class="card-head">
              <h3>Powody nieudanych rozmów</h3>
              <span class="card-note">{stats.failed} nieudanych</span>
            </div>
            {#if stats.failure_reasons.length === 0}
              <p class="muted small">Brak nieudanych rozmów w tym okresie.</p>
            {:else}
              {@render rankedBars(stats.failure_reasons, reasonMax, "tone-failed")}
            {/if}
          </div>

          <div class="card">
          <div class="card-head">
            <h3>Najczęstsze pytania</h3>
            <span class="card-note">tematy poruszane przez rozmówców</span>
          </div>
          {#if stats.top_topics.length === 0}
            <p class="muted small">Rozmówcy nie poruszyli jeszcze rozpoznawalnych tematów.</p>
          {:else}
            {@render rankedBars(stats.top_topics, topicMax, "tone-topic")}
          {/if}
          </div>
        </div>
        {/key}
      </div>
    {/if}
  {/if}

  <!-- ============================ KONTEKST ============================ -->
  <!-- Poza łańcuchem zakładek: kartka zostaje zamontowana, żeby przełączenie zakładki nie kasowało szkicu. -->
  {#if !loading && knowledgeEnabled}
    <div hidden={activeTab !== "context"}>
      <ContextSheet active={activeTab === "context"} {venue} />
    </div>
  {/if}
</div>

<style>
  .assistants-page {
    --c-booked: #ff52a2;
    --c-handoff: #7c5cfc;
    --c-info: #22b8cf;
    --c-failed: #e8590c;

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

  .eyebrow {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
  }

  /* --- nagłówek --- */














  .integration-notice {
    display: flex;
    align-items: center;
    gap: 12px;
    background: var(--amber-soft);
    border: 1px solid var(--amber-border);
    color: var(--amber-text);
    font-size: 14px;
    padding: 12px 16px;
    border-radius: 10px;
    margin-bottom: 16px;
  }

  /* --- zakładki --- */

  .tabs {
    display: inline-flex;
    flex-wrap: wrap;
    gap: 4px;
    background: var(--surface-3);
    border-radius: 12px;
    padding: 4px;
    margin-bottom: 20px;
  }

  .tab {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: none;
    border: none;
    border-radius: 9px;
    padding: 10px 18px;
    font-family: inherit;
    font-size: 14px;
    font-weight: 600;
    color: var(--text-500);
    cursor: pointer;
    transition: background-color 0.2s ease, color 0.2s ease;
  }

  .tab i {
    font-size: 12px;
  }

  .tab:hover {
    color: var(--text-dark);
  }

  .tab.active {
    background: var(--segment-active);
    color: var(--text-dark);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  }

  .tab.active i {
    color: var(--pink);
  }

  /* --- kafelki asystentów (jak lista lokalizacji) --- */

  .status-badge {
    position: relative;
    z-index: 1;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--text-500);
    flex-shrink: 0;
  }

  .status-dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--dot-muted);
  }

  .status-active .status-dot {
    background: #22c55e;
  }

  .status-offline .status-dot {
    background: var(--dot-muted);
  }

  .status-in-call .status-dot {
    background: var(--pink);
    animation: pulse 1.6s infinite;
  }

  @keyframes pulse {
    0% {
      box-shadow: 0 0 0 0 rgba(255, 82, 162, 0.6);
    }
    70% {
      box-shadow: 0 0 0 8px rgba(255, 82, 162, 0);
    }
    100% {
      box-shadow: 0 0 0 0 rgba(255, 82, 162, 0);
    }
  }

  /* --- rozmowy na żywo --- */

  .live {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 18px 20px;
    margin-bottom: 22px;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
  }

  .live.has-calls {
    border-color: var(--pink-border);
    box-shadow: 0 10px 30px -18px rgba(255, 82, 162, 0.55);
  }

  .live-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }

  .live-head h2 {
    display: flex;
    align-items: center;
    gap: 10px;
    margin: 0;
    font-size: 17px;
    color: var(--text-dark);
  }

  .live-dot {
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: var(--dot-muted);
  }

  .live-dot.on {
    background: #ef4444;
    animation: live-pulse 1.4s infinite;
  }

  @keyframes live-pulse {
    0% {
      box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.55);
    }
    70% {
      box-shadow: 0 0 0 9px rgba(239, 68, 68, 0);
    }
    100% {
      box-shadow: 0 0 0 0 rgba(239, 68, 68, 0);
    }
  }

  .live-count {
    min-width: 22px;
    padding: 2px 8px;
    border-radius: 999px;
    background: var(--pink);
    color: #fff;
    font-size: 12px;
    font-weight: 700;
    text-align: center;
  }

  .live-note {
    font-size: 12.5px;
    color: var(--text-400);
  }

  .live-empty {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 14px 16px;
    border-radius: 12px;
    background: var(--surface-2);
    color: var(--text-500);
  }

  .live-empty i {
    font-size: 20px;
    color: var(--text-300);
  }

  .live-empty p {
    margin: 0;
    font-size: 14px;
    line-height: 1.5;
  }

  .live-layout {
    display: grid;
    grid-template-columns: minmax(240px, 1fr) minmax(0, 1.6fr);
    gap: 16px;
    align-items: start;
  }

  .live-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .live-item {
    width: 100%;
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 14px;
    border-radius: 12px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: inherit;
    font: inherit;
    text-align: left;
    cursor: pointer;
    transition: border-color 0.15s ease, background 0.15s ease;
  }

  .live-item:hover {
    border-color: var(--pink-border);
  }

  .live-item.open {
    border-color: var(--pink);
    background: var(--pink-soft);
  }

  .live-icon {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    flex-shrink: 0;
    border-radius: 50%;
    background: var(--pink);
    color: #fff;
    font-size: 14px;
    animation: ring 2.4s ease-in-out infinite;
  }

  @keyframes ring {
    0%,
    100% {
      transform: rotate(0);
    }
    4%,
    12% {
      transform: rotate(-12deg);
    }
    8%,
    16% {
      transform: rotate(12deg);
    }
    20% {
      transform: rotate(0);
    }
  }

  .live-text {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
    flex: 1;
  }

  .live-text strong {
    font-size: 14px;
    color: var(--text-dark);
  }

  .live-last {
    font-size: 12.5px;
    color: var(--text-500);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .live-time {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 2px;
    flex-shrink: 0;
  }

  .live-timer {
    font-variant-numeric: tabular-nums;
    font-weight: 700;
    font-size: 14px;
    color: var(--pink-text);
  }

  .live-started {
    font-size: 11.5px;
    color: var(--text-400);
  }

  .live-transcript {
    border: 1px solid var(--border);
    border-radius: 12px;
    background: var(--surface-2);
    overflow: hidden;
  }

  .live-transcript-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 14px;
    border-bottom: 1px solid var(--border);
    background: var(--surface);
    font-size: 14px;
    color: var(--text-dark);
  }

  .live-turns {
    display: flex;
    flex-direction: column;
    gap: 8px;
    max-height: 320px;
    overflow-y: auto;
    padding: 14px;
  }

  .turn {
    max-width: 85%;
    padding: 8px 12px;
    border-radius: 14px;
    font-size: 14px;
    line-height: 1.45;
  }

  .turn p {
    margin: 2px 0 0;
    color: var(--text-800);
    overflow-wrap: anywhere;
  }

  .turn-role {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    color: var(--text-400);
  }

  .turn-assistant {
    align-self: flex-start;
    background: var(--surface);
    border: 1px solid var(--border);
    border-bottom-left-radius: 4px;
  }

  .turn-user {
    align-self: flex-end;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    border-bottom-right-radius: 4px;
  }

  .turn-user .turn-role {
    color: var(--pink-text);
  }

  .typing {
    display: inline-flex;
    gap: 4px;
    padding: 6px 2px 0;
  }

  .typing span {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: var(--text-300);
    animation: typing 1.2s infinite ease-in-out;
  }

  .typing span:nth-child(2) {
    animation-delay: 0.15s;
  }

  .typing span:nth-child(3) {
    animation-delay: 0.3s;
  }

  @keyframes typing {
    0%,
    80%,
    100% {
      opacity: 0.3;
      transform: translateY(0);
    }
    40% {
      opacity: 1;
      transform: translateY(-3px);
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .live-dot.on,
    .live-icon,
    .typing span {
      animation: none;
    }
  }

  @media (max-width: 760px) {
    .live-layout {
      grid-template-columns: 1fr;
    }
  }


  /* --- głos --- */

  .voice-card {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 12px 14px;
    border-radius: 12px;
    border: 1px solid var(--pink-border);
    background: var(--pink-soft);
    margin-bottom: 10px;
  }

  .voice-avatar {
    display: grid;
    place-items: center;
    width: 40px;
    height: 40px;
    flex-shrink: 0;
    border-radius: 50%;
    background: var(--pink);
    color: #fff;
  }

  .voice-text {
    display: flex;
    flex-direction: column;
    gap: 2px;
    flex: 1;
    min-width: 0;
  }

  .voice-text strong {
    color: var(--text-dark);
  }

  .voice-text span {
    font-size: 12.5px;
    color: var(--text-500);
  }

  .voice-badge {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 12px;
    font-weight: 700;
    color: var(--pink-text);
    flex-shrink: 0;
  }

  /* --- panel edycji asystenta --- */

  .detail {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 24px;
  }

  .detail-head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 20px;
    flex-wrap: wrap;
    margin-bottom: 20px;
  }

  .detail-title {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 4px;
  }

  .detail-title h2 {
    font-size: 26px;
    font-weight: 700;
    letter-spacing: -0.4px;
  }

  .detail-head-actions {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
  }

  .power {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    margin-left: 6px;
    padding-left: 16px;
    border-left: 1px solid var(--border-soft);
    font-size: 13px;
    font-weight: 600;
    color: var(--text-500);
    cursor: pointer;
  }

  .toggle-switch {
    position: relative;
    display: inline-block;
    flex-shrink: 0;
  }

  .toggle-switch input {
    position: absolute;
    inset: 0;
    opacity: 0;
    margin: 0;
    cursor: pointer;
    z-index: 1;
  }

  .toggle-track {
    display: block;
    width: 44px;
    height: 24px;
    background: var(--border-gray);
    border-radius: 999px;
    position: relative;
    transition: background-color 0.2s ease;
  }

  .toggle-thumb {
    position: absolute;
    top: 2px;
    left: 2px;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: white;
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.2);
    transition: transform 0.2s ease;
  }

  .toggle-switch input:checked ~ .toggle-track {
    background: var(--pink);
  }

  .toggle-switch input:checked ~ .toggle-track .toggle-thumb {
    transform: translateX(20px);
  }

  .toggle-switch input:disabled ~ .toggle-track {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .config-grid {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 16px;
  }

  .panel {
    background: var(--surface-2);
    border: 1px solid var(--border-soft);
    border-radius: 14px;
    padding: 20px;
  }

  .panel-wide {
    grid-column: 1 / -1;
  }

  .panel h3 {
    font-size: 15px;
    font-weight: 700;
    margin-bottom: 14px;
  }

  .panel h3 i {
    color: var(--pink);
    font-size: 13px;
    margin-right: 6px;
  }

  .lead {
    color: var(--text-600);
    font-size: 14px;
    margin: -4px 0 16px;
  }

  .field {
    margin-bottom: 14px;
  }

  .field:last-child {
    margin-bottom: 0;
  }

  .field label {
    display: block;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--text-600);
    margin-bottom: 6px;
  }

  .input {
    width: 100%;
    padding: 11px 13px;
    border: 1px solid var(--border-strong);
    border-radius: 10px;
    font-size: 14.5px;
    font-family: inherit;
    background: var(--surface);
    color: var(--text-dark);
    resize: vertical;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
  }

  .input:focus {
    outline: none;
    border-color: var(--pink);
    box-shadow: 0 0 0 3px rgba(255, 82, 162, 0.12);
  }

  .input.invalid {
    border-color: var(--pink-text);
  }

  .hint {
    margin-top: 6px;
    font-size: 12.5px;
    color: var(--text-400);
  }

  .field-error {
    margin-top: 6px;
    font-size: 12.5px;
    color: var(--pink-text);
  }

  .field-foot {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }

  .preview {
    background: var(--surface);
    border: 1px dashed var(--border-strong);
    border-radius: 12px;
    padding: 14px 16px;
  }

  .preview-label {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
  }

  .preview p {
    margin: 4px 0 8px;
    font-size: 14.5px;
    color: var(--text-dark);
  }

  .link-btn {
    background: none;
    border: none;
    padding: 0;
    font-family: inherit;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--pink);
    cursor: pointer;
  }

  .link-btn:hover {
    text-decoration: underline;
  }

  .save-bar {
    position: sticky;
    bottom: 12px;
    z-index: 5;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    flex-wrap: wrap;
    margin-top: 18px;
    padding: 12px 16px;
    background: color-mix(in srgb, var(--surface) 94%, transparent);
    backdrop-filter: blur(8px);
    border: 1px solid var(--border);
    border-radius: 12px;
    transition: border-color 0.2s ease, box-shadow 0.2s ease;
  }

  .save-bar.dirty {
    border-color: var(--pink);
    box-shadow: 0 8px 22px rgba(255, 82, 162, 0.16);
  }

  .save-state {
    font-size: 13.5px;
    color: var(--text-450);
  }

  .save-state .ok {
    color: #22c55e;
  }

  .dirty-dot {
    color: var(--pink);
    font-size: 8px;
    margin-right: 4px;
    vertical-align: middle;
  }

  .save-actions {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

  /* --- przyciski --- */

  .btn-primary,
  .btn-outline {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    border-radius: 10px;
    padding: 10px 18px;
    font-size: 14px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.2s ease, border-color 0.2s ease, color 0.2s ease;
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-outline {
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
  }

  .btn-outline:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .btn-live {
    border-color: var(--pink);
    color: var(--pink);
    background: var(--pink-soft);
  }

  .btn-primary:disabled,
  .btn-outline:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 14px;
    margin: 14px 0;
  }

  .warning {
    display: flex;
    align-items: center;
    gap: 8px;
    background: var(--amber-soft);
    border: 1px solid var(--amber-border);
    color: var(--amber-text);
    border-radius: 10px;
    padding: 9px 12px;
    font-size: 13px;
    margin-bottom: 12px;
  }

  .form-actions {
    display: flex;
    align-items: center;
    gap: 14px;
    margin-top: 6px;
  }

  .saved-note {
    font-size: 13.5px;
    font-weight: 600;
    color: #22c55e;
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 12px;
    padding: 56px 20px;
    text-align: center;
    color: var(--text-400);
    background: var(--surface);
    border: 1px dashed var(--border-gray);
    border-radius: 14px;
  }

  .empty-state i {
    font-size: 28px;
    color: var(--text-100);
  }

  /* --- początek rozmowy --- */

  .intro-layout {
    display: grid;
    grid-template-columns: minmax(0, 1.5fr) minmax(0, 1fr);
    gap: 28px;
    align-items: start;
  }

  .intro-panel,
  .preview-panel {
    background: var(--surface);
    padding: 32px 36px;
  }

  .intro-panel h3,
  .preview-panel h3 {
    font-size: 16px;
    margin-bottom: 12px;
  }

  .intro-panel .lead {
    margin: 0 0 28px;
    line-height: 1.65;
    max-width: 62ch;
  }

  .intro-panel .field label {
    font-size: 13.5px;
    margin-bottom: 10px;
  }

  .intro-panel .field-foot {
    margin-top: 10px;
  }

  .intro-panel .hint,
  .preview-panel .hint {
    margin-top: 10px;
    line-height: 1.6;
  }

  .intro-panel .field-foot .hint {
    margin-top: 0;
  }

  /* Pole przekierowania to osobna sprawa - oddzielamy je od tekstu początku rozmowy. */
  .intro-panel .field + .field {
    margin-top: 32px;
    padding-top: 32px;
    border-top: 1px solid var(--border-soft);
  }

  .intro-panel .field {
    margin-bottom: 0;
  }

  .intro-panel .warning {
    margin: 16px 0 0;
    line-height: 1.5;
  }

  .intro-panel .form-actions {
    margin-top: 32px;
  }

  .preview-panel .bubble {
    margin: 20px 0;
    padding: 16px 20px;
  }

  .preview-panel .bubble p {
    margin-top: 8px;
    line-height: 1.6;
  }

  .preview-panel {
    position: sticky;
    top: 100px;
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

  .bubble {
    margin: 14px 0;
    background: var(--surface-3);
    border-radius: 16px 16px 16px 4px;
    padding: 12px 16px;
  }

  .bubble-role {
    font-size: 10.5px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.4px;
    color: var(--text-300);
  }

  .bubble-role i {
    color: var(--pink);
    margin-right: 4px;
  }

  .bubble p {
    margin-top: 4px;
    font-size: 14.5px;
    color: var(--text-dark);
  }

  /* --- statystyki --- */

  .filters {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    gap: 16px 40px;
    margin-bottom: 28px;
  }

  .filter-group {
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .filter-label {
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.4px;
    text-transform: uppercase;
    color: var(--text-400);
  }

  .stats {
    display: flex;
    flex-direction: column;
    gap: 28px;
    transition: opacity 0.25s ease, transform 0.25s ease;
  }

  .stats.loading {
    opacity: 0.45;
    transform: scale(0.995);
  }

  /* pojawianie się danych: sekcje wjeżdżą kolejno, a słupki "rosną" po ich wejściu */

  @keyframes rise-in {
    from {
      opacity: 0;
      transform: translateY(14px);
    }
  }

  @keyframes grow-x {
    from {
      transform: scaleX(0);
    }
  }

  @keyframes grow-y {
    from {
      transform: scaleY(0);
    }
  }

  .stats > :global(*) {
    animation: rise-in 0.5s cubic-bezier(0.22, 1, 0.36, 1) both;
  }

  .stats > :global(:nth-child(2)) {
    animation-delay: 0.08s;
  }

  .stats > :global(:nth-child(3)) {
    animation-delay: 0.16s;
  }

  .stats > :global(:nth-child(4)) {
    animation-delay: 0.24s;
  }

  .kpi {
    animation: rise-in 0.45s cubic-bezier(0.22, 1, 0.36, 1) both;
  }

  .kpi:nth-child(2) {
    animation-delay: 0.05s;
  }

  .kpi:nth-child(3) {
    animation-delay: 0.1s;
  }

  .kpi:nth-child(4) {
    animation-delay: 0.15s;
  }

  .kpi:nth-child(5) {
    animation-delay: 0.2s;
  }

  .stacked-segment {
    transform-origin: left center;
    animation: grow-x 0.7s cubic-bezier(0.22, 1, 0.36, 1) 0.2s both;
  }

  .hour-bar {
    transform-origin: bottom center;
    animation: grow-y 0.6s cubic-bezier(0.22, 1, 0.36, 1) 0.3s both;
  }

  .ranked-fill {
    transform-origin: left center;
    animation: grow-x 0.7s cubic-bezier(0.22, 1, 0.36, 1) 0.35s both;
  }

  @media (prefers-reduced-motion: reduce) {
    .stats > :global(*),
    .kpi,
    .stacked-segment,
    .hour-bar,
    .ranked-fill {
      animation: none;
    }

    .stats {
      transition: none;
    }
  }

  .kpis {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
    gap: 16px;
  }

  .kpi {
    display: flex;
    flex-direction: column;
    gap: 6px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    padding: 20px 22px;
  }

  .kpi-value {
    font-size: 30px;
    font-weight: 700;
    letter-spacing: -0.5px;
    line-height: 1.1;
    font-variant-numeric: tabular-nums;
  }

  .kpi-label {
    display: flex;
    align-items: center;
    gap: 7px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-700);
  }

  .kpi-sub {
    font-size: 12px;
    color: var(--text-300);
  }

  .swatch {
    display: inline-block;
    width: 10px;
    height: 10px;
    border-radius: 3px;
    flex-shrink: 0;
  }

  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 16px;
    padding: 28px 30px;
    min-width: 0;
  }

  .card-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    margin-bottom: 24px;
  }

  .card-head h3 {
    font-size: 16px;
    font-weight: 700;
  }

  .card-note {
    font-size: 12.5px;
    color: var(--text-400);
  }

  .two-col {
    display: grid;
    grid-template-columns: repeat(2, minmax(0, 1fr));
    gap: 28px;
  }

  /* wyniki: pasek skumulowany z odstępem 2 px między segmentami */

  .stacked {
    display: flex;
    gap: 2px;
    height: 34px;
  }

  .stacked-segment {
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 6px;
    color: white;
    font-size: 12.5px;
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }

  .stacked-segment:first-child {
    border-radius: 8px 0 0 8px;
  }

  .stacked-segment:last-child {
    border-radius: 0 8px 8px 0;
  }

  .stacked-segment:only-child {
    border-radius: 8px;
  }

  /* godziny szczytu */

  .hours {
    display: grid;
    grid-template-columns: repeat(24, 1fr);
    gap: 6px;
    height: 220px;
    align-items: end;
  }

  .hour {
    position: relative;
    display: flex;
    flex-direction: column;
    justify-content: flex-end;
    height: 100%;
    padding-bottom: 20px;
  }

  .hour-bar {
    display: block;
    width: 100%;
    min-height: 2px;
    border-radius: 4px 4px 0 0;
    background: var(--pink-soft-3);
    transition: background-color 0.15s ease;
  }

  .hour.peak .hour-bar {
    background: var(--pink);
  }

  .hour:hover .hour-bar {
    background: var(--pink);
  }

  .hour-tick {
    position: absolute;
    bottom: 0;
    left: 50%;
    transform: translateX(-50%);
    font-size: 10.5px;
    color: var(--text-300);
    font-variant-numeric: tabular-nums;
  }

  .hour-tip {
    position: absolute;
    bottom: calc(100% - 14px);
    left: 50%;
    transform: translateX(-50%);
    z-index: 3;
    padding: 4px 8px;
    border-radius: 6px;
    background: var(--text-dark);
    color: var(--on-strong);
    font-size: 11.5px;
    font-weight: 600;
    white-space: nowrap;
    pointer-events: none;
    opacity: 0;
    transition: opacity 0.12s ease;
  }

  .hour:hover .hour-tip {
    opacity: 1;
  }

  .table-view {
    margin-top: 14px;
    font-size: 13px;
  }

  .table-view summary {
    cursor: pointer;
    color: var(--text-500);
    font-weight: 600;
  }

  .table-view table {
    margin-top: 8px;
    border-collapse: collapse;
    width: 100%;
    max-width: 280px;
  }

  .table-view th,
  .table-view td {
    text-align: left;
    padding: 4px 8px;
    border-bottom: 1px solid var(--border-soft);
    font-variant-numeric: tabular-nums;
  }

  /* rankingi: powody niepowodzeń i najczęstsze pytania */

  .ranked {
    list-style: none;
    display: flex;
    flex-direction: column;
    gap: 22px;
  }

  .ranked-head {
    display: flex;
    justify-content: space-between;
    gap: 12px;
    font-size: 14px;
  }

  .ranked-label {
    font-weight: 600;
    color: var(--text-dark);
  }

  .ranked-count {
    font-weight: 700;
    font-variant-numeric: tabular-nums;
  }

  .ranked-track {
    height: 8px;
    margin-top: 8px;
    background: var(--surface-3);
    border-radius: 4px;
  }

  .ranked-fill {
    height: 100%;
    border-radius: 4px;
  }

  .tone-topic {
    background: var(--pink);
  }

  .tone-failed {
    background: var(--c-failed);
  }

  .ranked-example {
    margin-top: 8px;
    font-size: 12.5px;
    font-style: italic;
    color: var(--text-400);
    overflow-wrap: anywhere;
  }

  /* --- węższe ekrany --- */

  @media (max-width: 1000px) {
    .intro-layout,
    .two-col {
      grid-template-columns: 1fr;
    }

    .preview-panel {
      position: static;
    }
  }

  @media (max-width: 760px) {


    .detail {
      padding: 18px 14px;
    }

    .intro-layout {
      gap: 20px;
    }

    .intro-panel,
    .preview-panel {
      padding: 22px 20px;
    }

    .config-grid {
      grid-template-columns: 1fr;
    }

    .power {
      margin-left: 0;
      padding-left: 0;
      border-left: none;
    }

    .tab {
      padding: 9px 12px;
    }
  }

  @media (max-width: 640px) {
    .back-link {
      margin-bottom: 16px;
    }






    .integration-notice {
      align-items: flex-start;
      padding: 12px 14px;
    }

    .integration-notice i {
      margin-top: 3px;
    }

    /* Zakładki w jednym wierszu, przewijane w poziomie zamiast zawijania do dwóch linii. */
    .tabs {
      display: flex;
      flex-wrap: nowrap;
      overflow-x: auto;
      scrollbar-width: none;
      margin-bottom: 16px;
    }

    .tabs::-webkit-scrollbar {
      display: none;
    }

    .tab {
      flex-shrink: 0;
      padding: 10px 14px;
      white-space: nowrap;
    }

    .detail {
      padding: 16px 12px;
    }

    .detail-title h2 {
      font-size: 22px;
      overflow-wrap: anywhere;
    }

    .detail-head {
      gap: 14px;
      margin-bottom: 16px;
    }

    .detail-head-actions {
      width: 100%;
    }

    .detail-head-actions .btn-outline {
      flex: 1 1 auto;
      padding: 12px 14px;
    }

    .power {
      width: 100%;
      justify-content: space-between;
      padding: 6px 2px 0;
    }

    .config-grid {
      gap: 12px;
    }

    .panel {
      padding: 16px 14px;
    }

    .input {
      padding: 12px 13px;
    }

    .chip {
      padding: 9px 14px;
    }

    /* Pasek zapisu: stan w pierwszej linii, przyciski w drugiej; „Usuń” jako sama ikona. */
    .save-bar {
      bottom: 8px;
      gap: 8px;
      padding: 10px 12px;
    }

    .save-state {
      flex: 1 1 100%;
      font-size: 12.5px;
    }

    .save-actions {
      flex: 1 1 100%;
      flex-wrap: nowrap;
      gap: 8px;
    }

    .save-actions .btn-outline {
      padding: 11px 14px;
    }

    .save-actions .btn-primary {
      flex: 1;
      padding: 11px 14px;
    }

    .intro-panel,
    .preview-panel {
      padding: 18px 16px;
    }

    .intro-panel .lead {
      margin-bottom: 20px;
    }

    .intro-panel .field + .field {
      margin-top: 24px;
      padding-top: 24px;
    }

    .intro-panel .form-actions {
      margin-top: 24px;
    }

    .intro-panel .form-actions .btn-primary {
      flex: 1;
      padding: 13px 18px;
    }

    /* --- statystyki --- */

    .filters {
      gap: 14px;
      margin-bottom: 20px;
    }

    .stats {
      gap: 16px;
    }

    .kpis {
      grid-template-columns: repeat(2, minmax(0, 1fr));
      gap: 10px;
    }

    .kpi {
      padding: 14px;
    }

    .kpi:first-child {
      grid-column: 1 / -1;
    }

    .kpi-value {
      font-size: 24px;
    }

    .kpi-label {
      font-size: 12.5px;
    }

    .card {
      padding: 18px 14px;
      border-radius: 14px;
    }

    .card-head {
      margin-bottom: 16px;
    }

    .two-col {
      gap: 16px;
    }

    .hours {
      gap: 3px;
      height: 170px;
    }

    /* Dymki skrajnych godzin wyrównane do krawędzi, żeby nie wystawały poza kartę. */
    .hour:nth-child(-n + 5) .hour-tip {
      left: 0;
      transform: none;
    }

    .hour:nth-last-child(-n + 5) .hour-tip {
      left: auto;
      right: 0;
      transform: none;
    }

    .ranked {
      gap: 18px;
    }
  }
  /* =====================================================================
     Wygląd „fancy” - jasny nagłówek z poświatami, gradienty marki, animacje wejścia
     ===================================================================== */

  .assistants-page {
    --ease: cubic-bezier(0.22, 1, 0.36, 1);
    --brand-gradient: linear-gradient(90deg, #ff52a2, #b44dff);
  }

  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(14px);
    }
    to {
      opacity: 1;
      transform: none;
    }
  }

  /* --- nagłówek: jasny, z delikatnymi poświatami w kolorach marki --- */

  .hero {
    position: relative;
    isolation: isolate;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 28px;
    flex-wrap: wrap;
    padding: 28px 30px;
    margin-bottom: 18px;
    border-radius: 24px;
    background: linear-gradient(135deg, var(--pink-soft), var(--surface) 45%, var(--surface));
    border: 1px solid var(--pink-border);
    color: var(--text-dark);
    overflow: hidden;
    box-shadow: 0 24px 60px -44px rgba(255, 82, 162, 0.55);
    animation: rise 0.6s var(--ease) both;
  }

  .hero-bg {
    position: absolute;
    inset: 0;
    z-index: -1;
    pointer-events: none;
  }

  .orb {
    position: absolute;
    border-radius: 50%;
    filter: blur(60px);
    will-change: transform;
  }

  .orb-1 {
    width: 34%;
    aspect-ratio: 1;
    top: -55%;
    right: 4%;
    background: #ff52a2;
    opacity: 0.16;
    animation: drift-1 19s ease-in-out infinite alternate;
  }

  .orb-2 {
    width: 30%;
    aspect-ratio: 1;
    bottom: -70%;
    left: 18%;
    background: #8b5cff;
    opacity: 0.12;
    animation: drift-2 23s ease-in-out infinite alternate;
  }

  .orb-3 {
    width: 20%;
    aspect-ratio: 1;
    top: 0;
    left: 52%;
    background: #ff8a5c;
    opacity: 0.08;
    animation: drift-3 17s ease-in-out infinite alternate;
  }

  @keyframes drift-1 {
    to {
      transform: translate(-30%, 30%) scale(1.15);
    }
  }

  @keyframes drift-2 {
    to {
      transform: translate(40%, -25%) scale(0.9);
    }
  }

  @keyframes drift-3 {
    to {
      transform: translate(-50%, 30%) scale(1.3);
    }
  }

  .hero-grid {
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(255, 82, 162, 0.07) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 82, 162, 0.07) 1px, transparent 1px);
    background-size: 36px 36px;
    mask-image: radial-gradient(ellipse at 12% 50%, #000 0%, transparent 55%);
    -webkit-mask-image: radial-gradient(ellipse at 12% 50%, #000 0%, transparent 55%);
  }

  .hero-main {
    display: flex;
    align-items: center;
    gap: 22px;
    min-width: 0;
    flex: 1 1 420px;
  }

  /* awatar asystenta: rozchodzące się kręgi, szybsze w trakcie rozmowy */
  .hero-avatar {
    position: relative;
    display: grid;
    place-items: center;
    width: 88px;
    height: 88px;
    flex-shrink: 0;
  }

  .avatar-core {
    position: relative;
    z-index: 1;
    display: grid;
    place-items: center;
    width: 68px;
    height: 68px;
    border-radius: 50%;
    background: linear-gradient(140deg, #ff52a2, #b44dff);
    box-shadow: 0 12px 28px -12px rgba(255, 82, 162, 0.7), inset 0 1px 0 rgba(255, 255, 255, 0.35);
    font-size: 26px;
    color: #fff;
    transition: filter 0.3s ease, box-shadow 0.3s ease;
  }

  .hero-avatar.offline .avatar-core {
    filter: grayscale(1);
    opacity: 0.6;
    box-shadow: none;
  }

  .avatar-ring {
    position: absolute;
    inset: 0;
    border-radius: 50%;
    border: 2px solid rgba(255, 82, 162, 0.4);
    opacity: 0;
  }

  .hero-avatar.active .avatar-ring {
    animation: ring-out 3.2s ease-out infinite;
  }

  .hero-avatar.in-call .avatar-ring {
    animation: ring-out 1.6s ease-out infinite;
  }

  .avatar-ring.ring-2 {
    animation-delay: 0.8s !important;
  }

  @keyframes ring-out {
    from {
      transform: scale(0.8);
      opacity: 0.9;
    }
    to {
      transform: scale(1.3);
      opacity: 0;
    }
  }

  .hero-text {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 6px;
    min-width: 0;
  }

  .hero-chip {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 4px 11px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: color-mix(in srgb, var(--surface) 75%, transparent);
    backdrop-filter: blur(8px);
    -webkit-backdrop-filter: blur(8px);
    font-size: 11.5px;
    font-weight: 700;
    letter-spacing: 0.4px;
    text-transform: uppercase;
    color: var(--text-500);
  }

  .chip-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: var(--dot-muted);
  }

  .chip-dot.active {
    background: #22c55e;
    animation: glow-green 1.8s ease-out infinite;
  }

  .chip-dot.in-call {
    background: #ef4444;
    animation: glow-red 1.2s ease-out infinite;
  }

  @keyframes glow-green {
    from {
      box-shadow: 0 0 0 0 rgba(34, 197, 94, 0.5);
    }
    to {
      box-shadow: 0 0 0 7px rgba(34, 197, 94, 0);
    }
  }

  @keyframes glow-red {
    from {
      box-shadow: 0 0 0 0 rgba(239, 68, 68, 0.55);
    }
    to {
      box-shadow: 0 0 0 7px rgba(239, 68, 68, 0);
    }
  }

  .hero-text h1 {
    margin: 4px 0 0;
    font-size: 34px;
    font-weight: 800;
    letter-spacing: -0.6px;
    line-height: 1.1;
    color: var(--text-dark);
  }

  .gradient-text {
    background: linear-gradient(90deg, #ff52a2, #b44dff);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
  }

  .hero-text p {
    margin: 0;
    max-width: 560px;
    font-size: 15px;
    line-height: 1.5;
    color: var(--text-500);
  }

  /* fala dźwięku - przygaszona, gdy asystent czeka, żywa w trakcie rozmowy */
  .wave {
    display: flex;
    align-items: center;
    gap: 3px;
    height: 20px;
    margin: 4px 0 0;
  }

  .wave span {
    width: 3px;
    height: 100%;
    border-radius: 3px;
    background: linear-gradient(180deg, #ff52a2, #b44dff);
    opacity: 0.3;
    transform: scaleY(0.18);
    transform-origin: center;
    transition: opacity 0.3s ease;
  }

  .wave.active span {
    opacity: 0.9;
    animation: wave 1s ease-in-out infinite;
    animation-delay: calc(var(--i) * -0.13s);
  }

  @keyframes wave {
    0%,
    100% {
      transform: scaleY(0.2);
    }
    50% {
      transform: scaleY(1);
    }
  }

  .hero-facts {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    margin: 4px 0 0;
    padding: 0;
    list-style: none;
  }

  .hero-facts li {
    display: inline-flex;
    align-items: center;
    gap: 7px;
    padding: 5px 11px;
    border-radius: 10px;
    border: 1px solid var(--border);
    background: color-mix(in srgb, var(--surface) 80%, transparent);
    font-size: 13px;
    color: var(--text-500);
  }

  .hero-facts i {
    font-size: 11px;
    color: var(--pink);
  }

  .hero-facts strong {
    color: var(--text-dark);
    font-weight: 700;
  }

  .hero-side {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    gap: 10px;
    flex-shrink: 0;
  }

  .usage-card {
    position: relative;
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 14px 20px 14px 14px;
    border-radius: 18px;
    border: 1px solid var(--border);
    background: color-mix(in srgb, var(--surface) 82%, transparent);
    backdrop-filter: blur(14px) saturate(140%);
    -webkit-backdrop-filter: blur(14px) saturate(140%);
    box-shadow: 0 14px 34px -26px rgba(17, 17, 17, 0.35);
  }

  .usage-ring {
    width: 76px;
    height: 76px;
    flex-shrink: 0;
    transform: rotate(-90deg);
  }

  .ring-track,
  .ring-fill {
    fill: none;
    stroke-width: 8;
  }

  .ring-track {
    stroke: var(--surface-3);
  }

  .ring-fill {
    stroke: url(#usage-gradient);
    stroke-linecap: round;
    transition: stroke-dashoffset 1s var(--ease);
  }

  .ring-label {
    position: absolute;
    left: 14px;
    width: 76px;
    text-align: center;
    font-size: 15px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    color: var(--text-dark);
  }

  .usage-text {
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .usage-value {
    font-size: 21px;
    font-weight: 800;
    font-variant-numeric: tabular-nums;
    color: var(--text-dark);
  }

  .usage-value small {
    font-size: 13px;
    font-weight: 600;
    color: var(--text-300);
  }

  .usage-note {
    font-size: 12.5px;
    color: var(--text-400);
  }

  .usage-left {
    font-size: 12.5px;
    font-weight: 700;
    color: var(--pink-text);
  }

  .btn-glass {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 10px 18px;
    border-radius: 12px;
    border: 1px solid var(--border);
    background: color-mix(in srgb, var(--surface) 82%, transparent);
    color: var(--text-dark);
    font-family: inherit;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease, transform 0.2s var(--ease);
  }

  .btn-glass i {
    color: var(--pink);
  }

  .btn-glass:hover {
    border-color: var(--pink-border);
    color: var(--pink-text);
    transform: translateY(-1px);
  }

  /* --- rozmowy na żywo --- */

  .live {
    border-radius: 20px;
    animation: rise 0.6s var(--ease) 0.08s both;
  }

  .live.has-calls {
    border: 1px solid transparent;
    background:
      linear-gradient(var(--surface), var(--surface)) padding-box,
      linear-gradient(120deg, #ff52a2, #b44dff, #ff8a5c, #ff52a2) border-box;
    background-size: 100% 100%, 300% 300%;
    animation:
      rise 0.6s var(--ease) 0.08s both,
      border-flow 6s linear infinite;
  }

  @keyframes border-flow {
    from {
      background-position: 0 0, 0% 50%;
    }
    to {
      background-position: 0 0, 300% 50%;
    }
  }

  .live-icon {
    background: linear-gradient(140deg, #ff52a2, #b44dff);
    box-shadow: 0 8px 18px -8px rgba(255, 82, 162, 0.8);
  }

  .live-count {
    background: var(--brand-gradient);
  }

  .live-item {
    transition: border-color 0.15s ease, background 0.15s ease, transform 0.2s var(--ease);
  }

  .live-item:hover {
    transform: translateX(2px);
  }

  .live-item.open {
    background: linear-gradient(120deg, var(--pink-soft), var(--surface) 75%);
  }

  .live-empty {
    border: 1px dashed var(--border);
    background: linear-gradient(120deg, var(--surface-2), var(--surface));
  }

  .live-empty i {
    display: grid;
    place-items: center;
    width: 42px;
    height: 42px;
    flex-shrink: 0;
    border-radius: 50%;
    background: var(--surface-3);
    font-size: 17px;
  }

  /* --- zakładki --- */

  .tabs {
    border-radius: 14px;
    padding: 5px;
    animation: rise 0.6s var(--ease) 0.14s both;
  }

  .tab {
    border-radius: 10px;
    transition: background-color 0.2s ease, color 0.2s ease, box-shadow 0.2s ease;
  }

  .tab.active {
    background: var(--brand-gradient);
    color: #fff;
    box-shadow: 0 8px 20px -10px rgba(255, 82, 162, 0.9);
  }

  .tab.active i {
    color: #fff;
  }

  /* --- konfiguracja asystenta --- */

  .detail {
    position: relative;
    border-radius: 22px;
    animation: rise 0.6s var(--ease) 0.2s both;
  }

  .detail::before {
    content: "";
    position: absolute;
    inset: 0 0 auto;
    height: 3px;
    border-radius: 22px 22px 0 0;
    background: linear-gradient(90deg, #ff52a2, #b44dff, #ff8a5c);
  }

  .detail-title h2 {
    font-size: 24px;
    font-weight: 800;
    letter-spacing: -0.3px;
  }

  .panel {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 18px;
    transition: border-color 0.2s ease, box-shadow 0.25s ease, transform 0.25s var(--ease);
    animation: rise 0.55s var(--ease) both;
  }

  .config-grid .panel:nth-child(1) {
    animation-delay: 0.26s;
  }

  .config-grid .panel:nth-child(2) {
    animation-delay: 0.32s;
  }

  .config-grid .panel:nth-child(3) {
    animation-delay: 0.38s;
  }

  .config-grid .panel:nth-child(4) {
    animation-delay: 0.44s;
  }

  .panel:hover {
    border-color: var(--pink-border);
    box-shadow: 0 18px 40px -28px rgba(255, 82, 162, 0.55);
  }

  .panel:focus-within {
    border-color: var(--pink-border);
    box-shadow: 0 0 0 4px var(--pink-soft);
  }

  .panel h3 {
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .panel h3 i {
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    margin-right: 0;
    border-radius: 10px;
    background: linear-gradient(140deg, #ff52a2, #b44dff);
    color: #fff;
    font-size: 12px;
    box-shadow: 0 6px 14px -6px rgba(255, 82, 162, 0.8);
  }

  .preview {
    background: linear-gradient(120deg, var(--pink-soft), var(--surface-2) 80%);
    border-radius: 14px;
  }

  .voice-card {
    background: linear-gradient(120deg, var(--pink-soft), var(--surface) 85%);
  }

  .voice-avatar {
    background: linear-gradient(140deg, #ff52a2, #b44dff);
    box-shadow: 0 8px 18px -8px rgba(255, 82, 162, 0.8);
  }

  /* --- przyciski --- */

  .btn-primary {
    background: var(--brand-gradient);
    border-color: transparent;
    color: #fff;
    box-shadow: 0 10px 22px -12px rgba(255, 82, 162, 0.9);
    transition: transform 0.2s var(--ease), box-shadow 0.2s ease, filter 0.2s ease;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--brand-gradient);
    filter: brightness(1.06);
    transform: translateY(-1px);
    box-shadow: 0 14px 28px -12px rgba(255, 82, 162, 0.95);
  }

  .btn-outline {
    transition: transform 0.2s var(--ease), border-color 0.2s ease, background-color 0.2s ease;
  }

  .btn-outline:hover:not(:disabled) {
    transform: translateY(-1px);
  }

  .save-bar {
    border-radius: 16px;
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
  }

  .save-bar.dirty {
    border-color: var(--pink-border);
    box-shadow: 0 16px 40px -22px rgba(255, 82, 162, 0.7);
  }

  /* --- statystyki --- */

  .kpi,
  .card {
    border-radius: 18px;
  }

  .kpi {
    position: relative;
    overflow: hidden;
    transition: transform 0.25s var(--ease), box-shadow 0.25s ease;
  }

  .kpi::before {
    content: "";
    position: absolute;
    inset: 0 0 auto;
    height: 3px;
    background: var(--brand-gradient);
    opacity: 0.85;
  }

  .kpi:hover {
    transform: translateY(-2px);
    box-shadow: 0 18px 36px -26px rgba(255, 82, 162, 0.6);
  }

  .intro-panel,
  .preview-panel {
    border-radius: 20px;
    animation: rise 0.55s var(--ease) 0.2s both;
  }

  @media (max-width: 760px) {
    .hero {
      padding: 22px 20px;
      border-radius: 22px;
    }

    .hero-main {
      flex-basis: 100%;
      gap: 16px;
      align-items: flex-start;
    }

    .hero-avatar {
      width: 72px;
      height: 72px;
    }

    .avatar-core {
      width: 58px;
      height: 58px;
      font-size: 22px;
    }

    .hero-text h1 {
      font-size: 28px;
    }

    .hero-side {
      width: 100%;
    }
  }

  @media (max-width: 480px) {
    .hero-main {
      flex-direction: column;
    }

    .hero-facts li {
      font-size: 12px;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .hero,
    .live,
    .live.has-calls,
    .tabs,
    .detail,
    .panel,
    .intro-panel,
    .preview-panel,
    .orb,
    .avatar-ring,
    .chip-dot,
    .wave span {
      animation: none !important;
    }

    .wave.active span {
      transform: scaleY(0.6);
    }
  }
</style>
