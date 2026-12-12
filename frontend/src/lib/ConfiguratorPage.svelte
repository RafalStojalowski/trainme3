<script>
  import { fade, fly, scale, slide } from "svelte/transition";
  import { flip } from "svelte/animate";
  import { cubicOut } from "svelte/easing";
  import { API_BASE } from "./api.js";

  // Konfigurator to osobny ekran poza systemem: uruchamia się po zalogowaniu, a „Przejdź do systemu”
  // zapisuje wybór (PUT /api/workspace) i otwiera system już w nowym kształcie.
  let { userName = "", onEnterSystem, onLogout, theme = "light", onToggleTheme } = $props();

  const STEPS = [
    { key: "venue", label: "Branża" },
    { key: "assistants", label: "Asystenci" },
    { key: "modules", label: "Moduły" },
    { key: "summary", label: "Podsumowanie" },
  ];

  const VENUE_INFO = {
    accommodation: { icon: "fa-bed", text: "Hotele, apartamenty i pokoje na wynajem. Rezerwacje na noce." },
    restaurant: { icon: "fa-utensils", text: "Stoliki i rezerwacje na godzinę dla wybranej liczby osób." },
    service_point: { icon: "fa-scissors", text: "Salony i serwisy: usługi z czasem trwania, stanowiska lub pracownicy." },
    clinic: { icon: "fa-stethoscope", text: "Gabinety i specjaliści: rodzaje wizyt, umawianie terminów, ochrona danych." },
  };

  const MODULE_ICONS = {
    assistant: "fa-headset",
    knowledge: "fa-book-open",
    venues: "fa-building",
    reservations: "fa-calendar-days",
    cleaning: "fa-broom",
    patient_cards: "fa-file-medical",
  };

  let step = $state(0);
  // Postęp kreatora 0..1 - pasek kroków i pasek w stopce.
  let progress = $derived(step / (STEPS.length - 1));
  let workspace = $state(null);
  let loading = $state(true);
  let loadError = $state("");
  let draft = $state(null);
  let saving = $state(false);
  let saveError = $state("");

  function draftFrom(ws) {
    const chosen = Object.fromEntries(ws.modules.map((m) => [m.key, m.chosen]));
    return {
      assistant_count: ws.settings.assistant_count,
      venue_type: ws.settings.venue_type,
      knowledge: chosen.knowledge,
      venues: chosen.venues,
      reservations: chosen.reservations,
      cleaning: chosen.cleaning,
      patient_cards: chosen.patient_cards,
      require_confirmation: ws.settings.require_confirmation,
      record_calls: ws.settings.record_calls,
      use_rooms: ws.settings.use_rooms ?? true,
    };
  }

  async function load() {
    try {
      const res = await fetch(`${API_BASE}/api/workspace`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();
      if (!data.settings) throw new Error("no settings");
      workspace = data;
      draft = draftFrom(data);
      loadError = "";
    } catch {
      loadError = "Nie udało się wczytać konfiguracji. Odśwież stronę, aby spróbować ponownie.";
    } finally {
      loading = false;
    }
  }

  load();

  let settings = $derived(workspace?.settings);
  let modulesByKey = $derived(Object.fromEntries((workspace?.modules ?? []).map((m) => [m.key, m])));
  // Karta pacjenta dotyczy wyłącznie gabinetów - w innych branżach w ogóle jej nie pokazujemy.
  let optionalModules = $derived(
    (workspace?.modules ?? []).filter((m) => !m.core && (m.key !== "patient_cards" || fitsVenueType(m))),
  );
  let venueTypes = $derived(settings?.venue_types ?? []);
  let chosenVenue = $derived(venueTypes.find((v) => v.key === draft?.venue_type));

  function fitsVenueType(module) {
    return module.venue_types.length === 0 || module.venue_types.includes(draft.venue_type);
  }

  // Pokoje wyłączyć można tylko w noclegach - w pozostałych branżach zasoby (stoliki, stanowiska) są zawsze.
  let roomsApply = $derived(draft?.venue_type === "accommodation");
  let roomsOn = $derived(!roomsApply || Boolean(draft?.use_rooms));

  // Moduł działa, gdy jest wybrany, pasuje do typu lokali i ma włączone moduły, od których zależy.
  function effective(key) {
    const module = modulesByKey[key];
    if (!module) return false;
    if (module.core) return true;
    return (
      Boolean(draft[key]) &&
      fitsVenueType(module) &&
      (!module.requires_rooms || roomsOn) &&
      module.requires.every((req) => effective(req))
    );
  }

  function blockedReason(module) {
    if (!fitsVenueType(module)) return "Niedostępny dla wybranej branży.";
    if (module.requires_rooms && !roomsOn) return "Wymaga pokoi w lokalach (moduł Lokale).";
    const missing = module.requires.filter((key) => !effective(key)).map((key) => modulesByKey[key]?.name);
    return missing.length ? `Wymaga modułu: ${missing.join(", ")}.` : "";
  }

  let payload = $derived(
    draft && workspace
      ? {
          assistant_count: draft.assistant_count,
          venue_type: draft.venue_type,
          knowledge: effective("knowledge"),
          venues: effective("venues"),
          reservations: effective("reservations"),
          cleaning: effective("cleaning"),
          patient_cards: effective("patient_cards"),
          require_confirmation: draft.require_confirmation,
          record_calls: draft.record_calls,
          use_rooms: roomsOn,
        }
      : null,
  );
  let savedPayload = $derived(workspace ? draftFrom(workspace) : null);
  let dirty = $derived(
    !!payload && !!savedPayload && Object.keys(payload).some((key) => payload[key] !== savedPayload[key]),
  );
  let venueChanged = $derived(!!draft && !!settings && draft.venue_type !== settings.venue_type);

  let minutes = $derived(draft && settings ? draft.assistant_count * settings.minutes_per_assistant : 0);
  let assistantsToDisable = $derived(
    draft && settings ? Math.max(0, settings.active_assistants - draft.assistant_count) : 0,
  );

  // Co będzie w systemie po przejściu - podgląd na ostatnim kroku.
  let systemSections = $derived.by(() => {
    if (!payload) return [];
    const sections = [
      { icon: "fa-headset", label: `Wirtualni asystenci (${payload.assistant_count}, ${minutes} min)` },
      { icon: "fa-comments", label: "Podsumowania rozmów" },
      { icon: "fa-file-lines", label: "Raporty z rozmów" },
      { icon: "fa-circle-info", label: "Główne informacje" },
    ];
    if (payload.knowledge) sections.push({ icon: "fa-book-open", label: "Baza wiedzy asystentów" });
    if (payload.venues) {
      const label = roomsApply
        ? payload.use_rooms
          ? "Lokale, szczegóły lokali i pokoje"
          : "Lokale i szczegóły lokali (rezerwacja całego lokalu)"
        : "Lokale i szczegóły lokali";
      sections.push({ icon: "fa-building", label });
    }
    if (payload.reservations) {
      sections.push({ icon: "fa-calendar-days", label: "Rezerwacje i kalendarz" });
    }
    if (payload.cleaning) sections.push({ icon: "fa-broom", label: "Serwis sprzątający" });
    if (payload.patient_cards) sections.push({ icon: "fa-file-medical", label: "Karta pacjenta" });
    return sections;
  });

  function chooseVenueType(key) {
    if (key === draft.venue_type) return;
    draft.venue_type = key;
    // Gabinety mogą być medyczne - przy wyborze tej branży domyślnie wyłączamy nagrywanie.
    if (key === "clinic") draft.record_calls = false;
  }

  function changeCount(delta) {
    const next = draft.assistant_count + delta;
    if (next >= 1 && next <= settings.max_assistants) draft.assistant_count = next;
  }

  async function enterSystem() {
    if (saving) return;
    saveError = "";
    // Pierwsze zatwierdzenie zapisujemy zawsze, nawet bez zmian - dopiero ono oznacza konto jako skonfigurowane.
    if (!dirty && settings.configured) {
      onEnterSystem(workspace);
      return;
    }
    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/workspace`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      });
      if (!res.ok) {
        const body = await res.json().catch(() => null);
        saveError =
          [409, 422, 503].includes(res.status) && typeof body?.detail === "string"
            ? body.detail
            : "Nie udało się zapisać konfiguracji. Spróbuj ponownie.";
        return;
      }
      onEnterSystem(await res.json());
    } catch {
      saveError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }
</script>

<div class="wizard">
  <div class="wizard-glow" aria-hidden="true">
    <span class="glow glow-1"></span>
    <span class="glow glow-2"></span>
  </div>

  <header class="wizard-header">
    <span class="logo">Train<span class="highlight">Me</span> <span class="logo-sub">konfigurator</span></span>
    <div class="header-actions">
      {#if userName}<span class="user"><i class="fa-solid fa-circle-user"></i> {userName}</span>{/if}
      <button
        type="button"
        class="icon-btn"
        onclick={onToggleTheme}
        aria-label={theme === "dark" ? "Włącz jasny motyw" : "Włącz ciemny motyw"}
      >
        <i class="fa-solid {theme === 'dark' ? 'fa-sun' : 'fa-moon'}"></i>
      </button>
      <button type="button" class="link-btn" onclick={onLogout}>Wyloguj się</button>
    </div>
  </header>

  <main class="wizard-body">
    {#if loading}
      <div class="loading">
        <span class="spinner" aria-hidden="true"></span>
        <p class="muted">Ładowanie konfiguracji...</p>
      </div>
    {:else if loadError}
      <div class="form-error">{loadError}</div>
    {:else}
      <div class="layout">
        <div class="main-col">
          <div class="intro">
            <span class="eyebrow"><i class="fa-solid fa-wand-magic-sparkles"></i> Konfigurator systemu</span>
            <h1>Złóż swój <span class="highlight">system</span></h1>
            <p class="muted">
              Wybierz, czego potrzebujesz. Możesz tu wrócić w każdej chwili z menu konta - wyłączenie modułu niczego
              nie usuwa.
            </p>
          </div>

          <ol class="steps" style="--progress: {progress}">
            <span class="steps-track" aria-hidden="true"><span class="steps-fill"></span></span>
            {#each STEPS as item, index (item.key)}
              <li>
                <button
                  type="button"
                  class:active={step === index}
                  class:done={step > index}
                  aria-current={step === index ? "step" : undefined}
                  onclick={() => (step = index)}
                >
                  <span class="step-no">
                    {#if step > index}<i class="fa-solid fa-check"></i>{:else}{index + 1}{/if}
                  </span>
                  <span class="step-label">{item.label}</span>
                </button>
              </li>
            {/each}
          </ol>

          {#key step}
            <section class="step-panel" in:fly={{ y: 16, duration: 360, easing: cubicOut }}>
              {#if STEPS[step].key === "venue"}
                <h2>Jaką działalność obsługuje system?</h2>
                <p class="muted lead">
                  Od branży zależą lokale, sposób rezerwacji i słownictwo asystenta. Jedno konto = jedna branża.
                </p>
                <div class="venue-grid">
                  {#each venueTypes as venueType, index (venueType.key)}
                    <button
                      type="button"
                      class="venue-card"
                      class:selected={draft.venue_type === venueType.key}
                      disabled={!venueType.available}
                      style="--delay: {index * 60}ms"
                      onclick={() => chooseVenueType(venueType.key)}
                    >
                      <span class="venue-icon"><i class="fa-solid {VENUE_INFO[venueType.key]?.icon ?? 'fa-store'}"></i></span>
                      <strong>{venueType.label}</strong>
                      <span class="venue-text">{VENUE_INFO[venueType.key]?.text ?? ""}</span>
                      {#if !venueType.available}
                        <span class="soon">wkrótce</span>
                      {:else if draft.venue_type === venueType.key}
                        <span class="check-badge" in:scale={{ duration: 220, start: 0.4 }}><i class="fa-solid fa-check"></i></span>
                      {/if}
                    </button>
                  {/each}
                </div>
                {#if venueChanged}
                  <p class="notice" transition:slide={{ duration: 200 }}>
                    <i class="fa-solid fa-circle-info"></i>
                    Lokale dotychczasowej branży zostaną ukryte (nie usunięte) i wrócą, gdy przywrócisz poprzedni wybór.
                  </p>
                {/if}
              {:else if STEPS[step].key === "assistants"}
                <h2>Wirtualni asystenci</h2>
                <p class="muted lead">
                  Moduł podstawowy. Każdy asystent to {settings.minutes_per_assistant} minut rozmów w puli konta.
                </p>
                <div class="card assistants-card">
                  <div class="assistants-top">
                    <div>
                      <span class="setting-label">Liczba asystentów</span>
                      <div class="stepper">
                        <button
                          type="button"
                          onclick={() => changeCount(-1)}
                          disabled={draft.assistant_count <= 1}
                          aria-label="Mniej asystentów"
                        >
                          <i class="fa-solid fa-minus"></i>
                        </button>
                        {#key draft.assistant_count}
                          <span class="stepper-value" in:fly={{ y: 10, duration: 220 }}>{draft.assistant_count}</span>
                        {/key}
                        <button
                          type="button"
                          onclick={() => changeCount(1)}
                          disabled={draft.assistant_count >= settings.max_assistants}
                          aria-label="Więcej asystentów"
                        >
                          <i class="fa-solid fa-plus"></i>
                        </button>
                      </div>
                    </div>
                    <div class="minutes-total">
                      <strong>{minutes.toLocaleString("pl-PL")}</strong>
                      <span>minut rozmów</span>
                    </div>
                  </div>
                  <div class="avatars" aria-hidden="true">
                    {#each Array.from({ length: draft.assistant_count }, (_, i) => i) as index (index)}
                      <span class="avatar" in:scale={{ duration: 240, start: 0.3 }}><i class="fa-solid fa-headset"></i></span>
                    {/each}
                  </div>
                  <div class="meter" aria-hidden="true">
                    <span style="width: {(draft.assistant_count / settings.max_assistants) * 100}%"></span>
                  </div>
                  <p class="muted small">
                    Głos, numer i powitanie ustawisz dla każdego asystenta w systemie. Maksymalnie {settings.max_assistants}.
                  </p>
                  {#if assistantsToDisable > 0}
                    <p class="warning" transition:slide={{ duration: 200 }}>
                      <i class="fa-solid fa-triangle-exclamation"></i>
                      {assistantsToDisable === 1
                        ? "1 asystent zostanie wyłączony"
                        : `${assistantsToDisable} asystentów zostanie wyłączonych`}
                      (najnowsi) - nie zostaną usunięci.
                    </p>
                  {/if}
                </div>
                <label class="card check-card" class:checked={draft.record_calls}>
                  <span class="check-icon"><i class="fa-solid fa-microphone-lines"></i></span>
                  <span class="check-text">
                    <strong>Nagrywaj rozmowy</strong>
                    <span class="muted small">
                      {draft.venue_type === "clinic"
                        ? "W gabinetach rozmowy mogą zawierać dane o zdrowiu - domyślnie bez nagrywania. Transkrypcja zapisuje się zawsze."
                        : "Nagrania odsłuchasz w podsumowaniach rozmów. Transkrypcja zapisuje się zawsze."}
                    </span>
                  </span>
                  <span class="switch">
                    <input type="checkbox" bind:checked={draft.record_calls} aria-label="Nagrywaj rozmowy" />
                    <span class="slider" aria-hidden="true"></span>
                  </span>
                </label>
              {:else if STEPS[step].key === "modules"}
                <h2>Moduły systemu</h2>
                <p class="muted lead">Włącz funkcje, których potrzebujesz. Moduły zależne od innych włączą się razem z nimi.</p>
                <div class="module-list">
                  {#each optionalModules as module, index (module.key)}
                    {@const on = effective(module.key)}
                    {@const reason = blockedReason(module)}
                    <div class="module-card" class:on class:blocked={!!reason} style="--delay: {index * 50}ms">
                      <span class="module-icon" aria-hidden="true">
                        <i class="fa-solid {MODULE_ICONS[module.key] ?? 'fa-cube'}"></i>
                      </span>
                      <div class="module-text">
                        <strong>{module.name}</strong>
                        <span class="muted small">{module.description}</span>
                        {#if reason}<span class="hint"><i class="fa-solid fa-link"></i> {reason}</span>{/if}
                        {#if module.key === "venues" && on && roomsApply}
                          <div class="sub-option" transition:slide={{ duration: 220 }}>
                            <label class="inline-check">
                              <input type="checkbox" bind:checked={draft.use_rooms} />
                              <span>
                                W lokalach są pokoje
                                <span class="muted small block">
                                  {draft.use_rooms
                                    ? "Rezerwacje, ceny i pojemność ustawiasz osobno dla każdego pokoju."
                                    : "Rezerwuje się cały lokal - pojemność i cenę za noc ustawiasz przy lokalu."}
                                </span>
                              </span>
                            </label>
                            {#if savedPayload?.use_rooms && !draft.use_rooms && settings.configured}
                              <p class="notice" transition:slide={{ duration: 200 }}>
                                <i class="fa-solid fa-circle-info"></i>
                                Pokoje zostaną ukryte (nie usunięte). Ich rezerwacje pokażą się jako rezerwacje całego
                                lokalu i dalej blokują te terminy.
                              </p>
                            {/if}
                          </div>
                        {/if}
                        {#if module.key === "reservations" && on}
                          <div class="sub-option" transition:slide={{ duration: 220 }}>
                            <label class="inline-check">
                              <input type="checkbox" bind:checked={draft.require_confirmation} />
                              Rezerwacje przyjęte przez asystenta wymagają mojego potwierdzenia
                            </label>
                          </div>
                        {/if}
                      </div>
                      <label class="switch" title={reason || (on ? "Wyłącz moduł" : "Włącz moduł")}>
                        <input
                          type="checkbox"
                          checked={on}
                          disabled={!!reason}
                          onchange={(event) => (draft[module.key] = event.currentTarget.checked)}
                          aria-label={`Moduł: ${module.name}`}
                        />
                        <span class="slider" aria-hidden="true"></span>
                      </label>
                    </div>
                  {/each}
                </div>
              {:else}
                <h2>Twój system jest gotowy</h2>
                <p class="muted lead">Po przejściu do systemu zobaczysz dokładnie te sekcje.</p>
                <div class="summary-hero">
                  <span class="summary-icon"><i class="fa-solid {VENUE_INFO[draft.venue_type]?.icon ?? 'fa-store'}"></i></span>
                  <div>
                    <span class="muted small">Branża</span>
                    <strong>{chosenVenue?.label}</strong>
                  </div>
                  <div class="summary-minutes">
                    <strong>{minutes.toLocaleString("pl-PL")}</strong>
                    <span class="muted small">minut · {payload.assistant_count} asyst.</span>
                  </div>
                </div>
                <ul class="sections">
                  {#each systemSections as section, index (section.icon)}
                    <li style="--delay: {index * 70}ms"><i class="fa-solid {section.icon}"></i> {section.label}</li>
                  {/each}
                </ul>
                <p class="muted small summary-note">
                  <i class="fa-solid fa-shield-halved"></i>
                  Rozmowy {payload.record_calls ? "są nagrywane" : "nie są nagrywane"}{payload.reservations
                    ? ` · rezerwacje asystenta ${payload.require_confirmation ? "czekają na Twoje potwierdzenie" : "są od razu wiążące"}`
                    : ""}.
                </p>
              {/if}
            </section>
          {/key}
        </div>

        <aside class="preview" aria-label="Podgląd systemu">
          <div class="preview-bg" aria-hidden="true">
            <span class="orb orb-1"></span>
            <span class="orb orb-2"></span>
            <span class="orb orb-3"></span>
            <span class="grid"></span>
          </div>
          <div class="preview-inner">
            <span class="preview-eyebrow"><span class="live-dot"></span> Podgląd na żywo</span>
            <div class="preview-core">
              <span class="preview-core-icon">
                <i class="fa-solid {VENUE_INFO[draft.venue_type]?.icon ?? 'fa-store'}"></i>
              </span>
              <div>
                <span class="preview-muted">Twój system</span>
                <strong>{chosenVenue?.label}</strong>
              </div>
            </div>
            <div class="preview-stats">
              <div>
                <strong>{draft.assistant_count}</strong>
                <span>{draft.assistant_count === 1 ? "asystent" : "asystentów"}</span>
              </div>
              <div>
                <strong>{minutes.toLocaleString("pl-PL")}</strong>
                <span>minut</span>
              </div>
              <div>
                <strong>{systemSections.length}</strong>
                <span>sekcji</span>
              </div>
            </div>
            <ul class="preview-blocks">
              {#each systemSections as section (section.icon)}
                <li animate:flip={{ duration: 260 }} in:fly={{ x: 24, duration: 280 }} out:fade={{ duration: 160 }}>
                  <span class="block-icon"><i class="fa-solid {section.icon}"></i></span>
                  <span class="block-label">{section.label}</span>
                </li>
              {/each}
            </ul>
            <p class="preview-foot">
              <i class="fa-solid {payload.record_calls ? 'fa-microphone-lines' : 'fa-microphone-lines-slash'}"></i>
              {payload.record_calls ? "Rozmowy nagrywane" : "Bez nagrywania rozmów"}
            </p>
          </div>
        </aside>
      </div>
    {/if}
  </main>

  {#if !loading && !loadError}
    <footer class="wizard-footer">
      <span class="footer-progress" aria-hidden="true" style="width: {progress * 100}%"></span>
      <div class="footer-inner">
        <button type="button" class="btn-secondary" onclick={() => (step -= 1)} disabled={step === 0 || saving}>
          <i class="fa-solid fa-arrow-left"></i> Wstecz
        </button>
        {#if saveError}
          <span class="save-error">{saveError}</span>
        {:else if !settings.configured}
          <span class="muted small">Pierwsza konfiguracja - później zmienisz ją w menu konta.</span>
        {:else if dirty}
          <span class="muted small"><span class="dirty-dot"></span> Zmiany zostaną zapisane po przejściu do systemu.</span>
        {/if}
        {#if step < STEPS.length - 1}
          <div class="footer-right">
            <button type="button" class="link-btn" onclick={enterSystem} disabled={saving}>Przejdź do systemu</button>
            <button type="button" class="btn-primary" onclick={() => (step += 1)}>
              Dalej <i class="fa-solid fa-arrow-right"></i>
            </button>
          </div>
        {:else}
          <button type="button" class="btn-primary btn-launch" onclick={enterSystem} disabled={saving}>
            {saving ? "Zapisywanie..." : "Przejdź do systemu"} <i class="fa-solid fa-rocket"></i>
          </button>
        {/if}
      </div>
    </footer>
  {/if}
</div>

<style>
  .wizard {
    --ease: cubic-bezier(0.22, 1, 0.36, 1);
    --glass-border: rgba(255, 255, 255, 0.14);
    position: fixed;
    inset: 0;
    z-index: 40;
    display: flex;
    flex-direction: column;
    overflow-y: auto;
    background: var(--bg-color);
    isolation: isolate;
  }

  /* Delikatna różowa poświata w tle - ten sam motyw co ekran logowania. */
  .wizard-glow {
    position: fixed;
    inset: 0;
    z-index: -1;
    overflow: hidden;
    pointer-events: none;
  }

  .glow {
    position: absolute;
    border-radius: 50%;
    filter: blur(110px);
    opacity: 0.16;
  }

  .glow-1 {
    width: 520px;
    height: 520px;
    top: -220px;
    left: -160px;
    background: #ff52a2;
  }

  .glow-2 {
    width: 460px;
    height: 460px;
    bottom: -240px;
    right: 20%;
    background: #6d3bff;
    opacity: 0.1;
  }

  .wizard-header {
    position: sticky;
    top: 0;
    z-index: 5;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    padding: 16px 32px;
    border-bottom: 1px solid var(--border);
    background: color-mix(in srgb, var(--surface) 82%, transparent);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
  }

  .logo {
    font-size: 22px;
    font-weight: 800;
  }

  .logo-sub {
    margin-left: 6px;
    padding: 3px 9px;
    border-radius: 999px;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    color: var(--pink-text);
    font-size: 12px;
    font-weight: 700;
    vertical-align: middle;
  }

  .header-actions {
    display: flex;
    align-items: center;
    gap: 14px;
  }

  .user {
    font-size: 14px;
    font-weight: 600;
  }

  .user i {
    color: var(--text-400);
  }

  .wizard-body {
    flex: 1;
    width: 100%;
    max-width: 1240px;
    margin: 0 auto;
    padding: 36px 24px 120px;
  }

  .layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) 360px;
    gap: 32px;
    align-items: start;
  }

  .muted {
    color: var(--text-500);
  }

  .small {
    font-size: 13px;
  }

  .block {
    display: block;
  }

  .loading {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 14px;
    padding: 80px 0;
  }

  .spinner {
    width: 36px;
    height: 36px;
    border-radius: 50%;
    border: 3px solid var(--pink-soft-2);
    border-top-color: var(--pink);
    animation: spin 0.9s linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }

  /* ---------- Nagłówek i kroki ---------- */

  .intro {
    animation: rise 0.6s var(--ease) both;
  }

  .eyebrow {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 12px;
    padding: 6px 12px;
    border-radius: 999px;
    background: var(--surface);
    border: 1px solid var(--border);
    color: var(--text-600);
    font-size: 13px;
    font-weight: 600;
  }

  .eyebrow i {
    color: var(--pink);
  }

  .intro h1 {
    font-size: 40px;
    font-weight: 800;
    letter-spacing: -1px;
    margin-bottom: 8px;
  }

  .intro p {
    max-width: 620px;
  }

  .steps {
    position: relative;
    display: grid;
    grid-template-columns: repeat(4, 1fr);
    list-style: none;
    padding: 0;
    margin: 32px 0 28px;
  }

  .steps-track {
    position: absolute;
    top: 17px;
    left: 12.5%;
    right: 12.5%;
    height: 3px;
    border-radius: 3px;
    background: var(--border-strong);
  }

  .steps-fill {
    display: block;
    height: 100%;
    width: calc(var(--progress) * 100%);
    border-radius: inherit;
    background: linear-gradient(90deg, #ff52a2, #ff8ac2);
    transition: width 0.5s var(--ease);
  }

  .steps li {
    position: relative;
    display: flex;
    justify-content: center;
  }

  .steps button {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    padding: 0;
    border: none;
    background: none;
    color: var(--text-400);
    font-family: inherit;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: color 0.2s ease;
  }

  .steps button:hover {
    color: var(--text-800);
  }

  .step-no {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    background: var(--surface);
    border: 2px solid var(--border-strong);
    font-size: 13px;
    transition: all 0.3s var(--ease);
  }

  .steps button.done {
    color: var(--text-700);
  }

  .steps button.done .step-no {
    background: var(--pink);
    border-color: var(--pink);
    color: #fff;
  }

  .steps button.active {
    color: var(--text-dark);
  }

  .steps button.active .step-no {
    border-color: var(--pink);
    color: var(--pink);
    box-shadow: 0 0 0 6px rgba(255, 82, 162, 0.16);
    transform: scale(1.08);
  }

  /* ---------- Panele kroków ---------- */

  .step-panel h2 {
    font-size: 24px;
    font-weight: 700;
    letter-spacing: -0.3px;
    margin-bottom: 4px;
  }

  .lead {
    margin-bottom: 20px;
  }

  .venue-grid {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(210px, 1fr));
    gap: 14px;
  }

  .venue-card {
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 10px;
    padding: 22px;
    border: 1.5px solid var(--border);
    border-radius: 18px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    text-align: left;
    cursor: pointer;
    animation: rise 0.5s var(--ease) both;
    animation-delay: var(--delay);
    transition:
      border-color 0.25s ease,
      transform 0.25s var(--ease),
      box-shadow 0.25s ease;
  }

  .venue-icon {
    display: grid;
    place-items: center;
    width: 48px;
    height: 48px;
    border-radius: 14px;
    background: var(--surface-3);
    color: var(--text-500);
    font-size: 20px;
    transition: all 0.25s ease;
  }

  .venue-card strong {
    font-size: 16px;
  }

  .venue-text {
    font-size: 13px;
    color: var(--text-500);
  }

  .venue-card:hover:not(:disabled) {
    transform: translateY(-3px);
    box-shadow: 0 18px 36px -22px rgba(0, 0, 0, 0.35);
  }

  .venue-card.selected {
    border-color: var(--pink);
    background: linear-gradient(160deg, var(--pink-soft), var(--surface) 65%);
    box-shadow: 0 18px 40px -24px rgba(255, 82, 162, 0.7);
  }

  .venue-card.selected .venue-icon {
    background: var(--pink);
    color: #fff;
    box-shadow: 0 8px 18px -6px rgba(255, 82, 162, 0.7);
  }

  .venue-card:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }

  .check-badge {
    position: absolute;
    top: 14px;
    right: 14px;
    display: grid;
    place-items: center;
    width: 24px;
    height: 24px;
    border-radius: 50%;
    background: var(--pink);
    color: #fff;
    font-size: 11px;
  }

  .soon {
    position: absolute;
    top: 14px;
    right: 14px;
    padding: 3px 8px;
    border-radius: 999px;
    background: var(--surface-3);
    color: var(--text-500);
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
  }

  .notice,
  .warning {
    display: flex;
    gap: 8px;
    align-items: flex-start;
    margin-top: 14px;
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 13px;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    color: var(--pink-text);
  }

  .notice i,
  .warning i {
    margin-top: 2px;
  }

  .card {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 22px 24px;
    margin-bottom: 14px;
    border: 1px solid var(--border);
    border-radius: 18px;
    background: var(--surface);
  }

  .assistants-top {
    display: flex;
    flex-wrap: wrap;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
  }

  .setting-label {
    display: block;
    margin-bottom: 8px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-600);
  }

  .stepper {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .stepper button {
    display: grid;
    place-items: center;
    width: 42px;
    height: 42px;
    border: 1px solid var(--border-gray);
    border-radius: 12px;
    background: var(--surface);
    color: var(--text-800);
    cursor: pointer;
    transition: all 0.2s ease;
  }

  .stepper button:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
    transform: translateY(-1px);
  }

  .stepper button:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .stepper-value {
    min-width: 40px;
    text-align: center;
    font-size: 30px;
    font-weight: 800;
  }

  .minutes-total {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
  }

  .minutes-total strong {
    font-size: 34px;
    font-weight: 800;
    letter-spacing: -1px;
    background: linear-gradient(90deg, #ff52a2, #b44dff);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
  }

  .minutes-total span {
    color: var(--text-500);
    font-size: 13px;
  }

  .avatars {
    display: flex;
    flex-wrap: wrap;
    gap: 6px;
  }

  .avatar {
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    border-radius: 50%;
    background: var(--pink-soft);
    border: 1px solid var(--pink-border);
    color: var(--pink);
    font-size: 13px;
  }

  .meter {
    height: 6px;
    border-radius: 6px;
    background: var(--surface-3);
    overflow: hidden;
  }

  .meter span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: linear-gradient(90deg, #ff52a2, #b44dff);
    transition: width 0.4s var(--ease);
  }

  .check-card {
    flex-direction: row;
    align-items: center;
    gap: 14px;
    cursor: pointer;
    transition: border-color 0.2s ease;
  }

  .check-card.checked {
    border-color: var(--pink-border);
  }

  .check-icon {
    flex: none;
    display: grid;
    place-items: center;
    width: 42px;
    height: 42px;
    border-radius: 12px;
    background: var(--surface-3);
    color: var(--text-500);
    transition: all 0.2s ease;
  }

  .check-card.checked .check-icon {
    background: var(--pink-soft);
    color: var(--pink);
  }

  .check-text {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 2px;
  }

  .inline-check input {
    margin-top: 3px;
    accent-color: var(--pink);
  }

  .module-list {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  .module-card {
    display: flex;
    align-items: flex-start;
    gap: 16px;
    padding: 18px 20px;
    border: 1px solid var(--border);
    border-radius: 18px;
    background: var(--surface);
    animation: rise 0.45s var(--ease) both;
    animation-delay: var(--delay);
    transition:
      border-color 0.25s ease,
      box-shadow 0.25s ease,
      background-color 0.25s ease;
  }

  .module-card:hover:not(.blocked) {
    box-shadow: 0 14px 30px -24px rgba(0, 0, 0, 0.4);
  }

  .module-card.on {
    border-color: var(--pink-border);
    background: linear-gradient(120deg, var(--pink-soft), var(--surface) 55%);
  }

  .module-card.blocked {
    opacity: 0.65;
  }

  .module-icon {
    flex: none;
    display: grid;
    place-items: center;
    width: 46px;
    height: 46px;
    border-radius: 14px;
    background: var(--surface-3);
    color: var(--text-500);
    font-size: 18px;
    transition: all 0.25s ease;
  }

  .module-card.on .module-icon {
    background: var(--pink);
    color: #fff;
    box-shadow: 0 8px 18px -8px rgba(255, 82, 162, 0.8);
  }

  .module-text {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .hint {
    font-size: 13px;
    color: var(--text-500);
  }

  .sub-option {
    margin-top: 8px;
    padding: 10px 12px;
    border-radius: 12px;
    background: var(--surface);
    border: 1px dashed var(--pink-border);
  }

  .inline-check {
    display: flex;
    align-items: flex-start;
    gap: 8px;
    font-size: 14px;
    cursor: pointer;
  }

  .switch {
    position: relative;
    flex: none;
    width: 46px;
    height: 26px;
    cursor: pointer;
  }

  .switch input {
    position: absolute;
    inset: 0;
    z-index: 1;
    opacity: 0;
    margin: 0;
    cursor: inherit;
  }

  .switch input:disabled {
    cursor: not-allowed;
  }

  .slider {
    position: absolute;
    inset: 0;
    border-radius: 999px;
    background: var(--border-gray);
    transition: background-color 0.25s ease;
    pointer-events: none;
  }

  .slider::after {
    content: "";
    position: absolute;
    top: 3px;
    left: 3px;
    width: 20px;
    height: 20px;
    border-radius: 50%;
    background: var(--surface);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.25);
    transition: transform 0.3s var(--ease);
  }

  .switch input:checked + .slider {
    background: var(--pink);
  }

  .switch input:checked + .slider::after {
    transform: translateX(20px);
  }

  .switch input:focus-visible + .slider {
    outline: 2px solid var(--pink);
    outline-offset: 2px;
  }

  /* ---------- Podsumowanie ---------- */

  .summary-hero {
    display: flex;
    align-items: center;
    gap: 16px;
    padding: 20px 22px;
    margin-bottom: 16px;
    border-radius: 18px;
    border: 1px solid var(--pink-border);
    background: linear-gradient(120deg, var(--pink-soft), var(--surface) 70%);
  }

  .summary-hero > div {
    display: flex;
    flex-direction: column;
  }

  .summary-hero strong {
    font-size: 18px;
  }

  .summary-icon {
    display: grid;
    place-items: center;
    width: 52px;
    height: 52px;
    border-radius: 16px;
    background: var(--pink);
    color: #fff;
    font-size: 22px;
    box-shadow: 0 10px 22px -8px rgba(255, 82, 162, 0.8);
  }

  .summary-minutes {
    margin-left: auto;
    align-items: flex-end;
  }

  .summary-minutes strong {
    font-size: 26px;
    font-weight: 800;
  }

  .sections {
    list-style: none;
    padding: 0;
    margin: 0 0 14px;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(250px, 1fr));
    gap: 10px;
  }

  .sections li {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 14px 16px;
    border-radius: 14px;
    border: 1px solid var(--border);
    background: var(--surface);
    font-size: 14px;
    font-weight: 600;
    animation: rise 0.45s var(--ease) both;
    animation-delay: var(--delay);
  }

  .sections i {
    display: grid;
    place-items: center;
    width: 32px;
    height: 32px;
    border-radius: 10px;
    background: var(--pink-soft);
    color: var(--pink);
    flex: none;
  }

  .summary-note i {
    color: var(--pink);
    margin-right: 4px;
  }

  /* ---------- Podgląd na żywo (ciemna scena jak na ekranie logowania) ---------- */

  .preview {
    position: sticky;
    top: 92px;
    border-radius: 26px;
    background: #0b0b11;
    color: #fff;
    overflow: hidden;
    isolation: isolate;
    box-shadow: 0 40px 80px -40px rgba(11, 11, 17, 0.8);
    animation: rise 0.7s var(--ease) 0.1s both;
  }

  .preview-bg {
    position: absolute;
    inset: 0;
    z-index: -1;
  }

  .orb {
    position: absolute;
    border-radius: 50%;
    filter: blur(70px);
    will-change: transform;
  }

  .orb-1 {
    width: 70%;
    aspect-ratio: 1;
    top: -20%;
    right: -20%;
    background: #ff52a2;
    opacity: 0.55;
    animation: drift-1 19s ease-in-out infinite alternate;
  }

  .orb-2 {
    width: 80%;
    aspect-ratio: 1;
    bottom: -30%;
    left: -30%;
    background: #6d3bff;
    opacity: 0.42;
    animation: drift-2 23s ease-in-out infinite alternate;
  }

  .orb-3 {
    width: 45%;
    aspect-ratio: 1;
    top: 45%;
    left: 40%;
    background: #ff8a5c;
    opacity: 0.2;
    animation: drift-3 17s ease-in-out infinite alternate;
  }

  @keyframes drift-1 {
    to {
      transform: translate(-22%, 26%) scale(1.2);
    }
  }

  @keyframes drift-2 {
    to {
      transform: translate(26%, -20%) scale(0.85);
    }
  }

  @keyframes drift-3 {
    to {
      transform: translate(-40%, -30%) scale(1.35);
    }
  }

  .grid {
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(255, 255, 255, 0.06) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 255, 255, 0.06) 1px, transparent 1px);
    background-size: 40px 40px;
    mask-image: radial-gradient(ellipse at 50% 40%, #000 0%, transparent 75%);
    -webkit-mask-image: radial-gradient(ellipse at 50% 40%, #000 0%, transparent 75%);
  }

  .preview-inner {
    display: flex;
    flex-direction: column;
    gap: 16px;
    padding: 24px;
  }

  .preview-eyebrow {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    font-size: 12px;
    font-weight: 700;
    letter-spacing: 0.6px;
    text-transform: uppercase;
    color: rgba(255, 255, 255, 0.7);
  }

  .live-dot {
    width: 8px;
    height: 8px;
    border-radius: 50%;
    background: #5ee08a;
    box-shadow: 0 0 0 0 rgba(94, 224, 138, 0.6);
    animation: pulse 1.8s ease-out infinite;
  }

  @keyframes pulse {
    to {
      box-shadow: 0 0 0 8px rgba(94, 224, 138, 0);
    }
  }

  .preview-core,
  .preview-stats,
  .preview-blocks li {
    border: 1px solid var(--glass-border);
    background: linear-gradient(145deg, rgba(255, 255, 255, 0.14), rgba(255, 255, 255, 0.04));
    backdrop-filter: blur(18px) saturate(140%);
    -webkit-backdrop-filter: blur(18px) saturate(140%);
  }

  .preview-core {
    display: flex;
    align-items: center;
    gap: 14px;
    padding: 16px;
    border-radius: 18px;
  }

  .preview-core > div {
    display: flex;
    flex-direction: column;
  }

  .preview-core strong {
    font-size: 17px;
  }

  .preview-core-icon {
    display: grid;
    place-items: center;
    width: 46px;
    height: 46px;
    border-radius: 14px;
    background: #ff52a2;
    font-size: 19px;
    box-shadow: 0 0 30px 2px rgba(255, 82, 162, 0.45);
  }

  .preview-muted {
    font-size: 12px;
    color: rgba(255, 255, 255, 0.6);
  }

  .preview-stats {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    border-radius: 18px;
    overflow: hidden;
  }

  .preview-stats div {
    display: flex;
    flex-direction: column;
    align-items: center;
    padding: 12px 6px;
  }

  .preview-stats div + div {
    border-left: 1px solid var(--glass-border);
  }

  .preview-stats strong {
    font-size: 20px;
    font-weight: 800;
  }

  .preview-stats span {
    font-size: 11px;
    color: rgba(255, 255, 255, 0.6);
  }

  .preview-blocks {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .preview-blocks li {
    display: flex;
    align-items: center;
    gap: 12px;
    padding: 10px 12px;
    border-radius: 14px;
    font-size: 13px;
    font-weight: 600;
  }

  .block-icon {
    flex: none;
    display: grid;
    place-items: center;
    width: 30px;
    height: 30px;
    border-radius: 9px;
    background: rgba(255, 82, 162, 0.22);
    color: #ff8ac2;
  }

  .block-label {
    min-width: 0;
  }

  .preview-foot {
    margin: 0;
    font-size: 12px;
    color: rgba(255, 255, 255, 0.6);
  }

  .preview-foot i {
    margin-right: 6px;
    color: #ff8ac2;
  }

  /* ---------- Stopka ---------- */

  .wizard-footer {
    position: sticky;
    bottom: 0;
    z-index: 5;
    border-top: 1px solid var(--border);
    background: color-mix(in srgb, var(--surface) 86%, transparent);
    backdrop-filter: blur(14px);
    -webkit-backdrop-filter: blur(14px);
  }

  .footer-progress {
    position: absolute;
    top: -1px;
    left: 0;
    height: 2px;
    background: linear-gradient(90deg, #ff52a2, #b44dff);
    transition: width 0.5s var(--ease);
  }

  .footer-inner {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 16px;
    max-width: 1240px;
    margin: 0 auto;
    padding: 14px 24px;
  }

  .footer-right {
    display: flex;
    align-items: center;
    gap: 18px;
  }

  .dirty-dot {
    display: inline-block;
    width: 7px;
    height: 7px;
    margin-right: 6px;
    border-radius: 50%;
    background: var(--pink);
    vertical-align: middle;
  }

  .save-error {
    color: var(--pink-text);
    font-size: 14px;
  }

  .btn-primary {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 12px;
    padding: 12px 24px;
    font-size: 15px;
    font-weight: 600;
    font-family: inherit;
    cursor: pointer;
    transition:
      background-color 0.2s ease,
      transform 0.2s var(--ease),
      box-shadow 0.2s ease;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
    transform: translateY(-1px);
    box-shadow: 0 12px 24px -12px rgba(255, 82, 162, 0.9);
  }

  .btn-primary:hover:not(:disabled) i {
    transform: translateX(2px);
  }

  .btn-primary i {
    transition: transform 0.2s ease;
  }

  .btn-launch {
    flex-shrink: 0;
    white-space: nowrap;
    background: linear-gradient(90deg, #ff52a2, #b44dff);
    color: #fff;
    box-shadow: 0 12px 28px -14px rgba(255, 82, 162, 0.9);
  }

  .btn-launch:hover:not(:disabled) {
    background: linear-gradient(90deg, #ff3d96, #a33bff);
  }

  .btn-primary:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .btn-secondary {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 12px;
    padding: 11px 18px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
    transition: all 0.2s ease;
  }

  .btn-secondary:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .btn-secondary:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .link-btn {
    background: none;
    border: none;
    padding: 0;
    color: var(--text-500);
    font-family: inherit;
    font-size: 14px;
    cursor: pointer;
  }

  .link-btn:hover:not(:disabled) {
    color: var(--pink);
  }

  .icon-btn {
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    border-radius: 10px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text-500);
    font-size: 15px;
    cursor: pointer;
    transition: all 0.2s ease;
  }

  .icon-btn:hover {
    color: var(--pink);
    border-color: var(--pink-border);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 12px 16px;
    border-radius: 10px;
    font-size: 14px;
  }

  @keyframes rise {
    from {
      opacity: 0;
      transform: translateY(12px);
    }
    to {
      opacity: 1;
      transform: none;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .wizard *,
    .wizard *::before,
    .wizard *::after {
      animation-duration: 0.01ms !important;
      animation-iteration-count: 1 !important;
      transition-duration: 0.01ms !important;
    }
  }

  @media (max-width: 1020px) {
    .layout {
      grid-template-columns: 1fr;
    }

    /* Na węższych ekranach podgląd ląduje pod krokami jako zwykła karta. */
    .preview {
      position: relative;
      top: 0;
    }
  }

  @media (max-width: 640px) {
    .wizard-header {
      padding: 12px 16px;
    }

    .user {
      display: none;
    }

    .wizard-body {
      padding: 24px 16px 120px;
    }

    .intro h1 {
      font-size: 28px;
    }

    .step-label {
      font-size: 12px;
    }

    .summary-hero {
      flex-wrap: wrap;
    }

    .summary-minutes {
      margin-left: 0;
      align-items: flex-start;
    }

    .footer-inner {
      flex-wrap: wrap;
      padding: 12px 16px;
    }

    .footer-inner > span {
      order: -1;
      flex-basis: 100%;
    }
  }
</style>
