<script>
  import { onDestroy } from "svelte";
  import { API_BASE } from "./api.js";
  import { DEFAULT_VENUE, capitalize } from "./venue.js";

  // active = zakładka jest widoczna (komponent zostaje zamontowany także po jej opuszczeniu, żeby nie gubić szkicu).
  let { active = true, venue = DEFAULT_VENUE } = $props();

  const MAX_SECTIONS = 20;
  const MAX_ITEMS = 20;

  let loading = $state(true);
  let loadError = $state("");
  let sections = $state([]);
  let locations = $state([]);
  let maxChars = $state(8000);

  let saving = $state(false);
  let error = $state("");
  let savedFlash = $state(false);
  let savedFlashTimeout;

  // Ostatni stan z serwera - do wykrywania zmian i przycisku „Odrzuć”.
  let lastData = null;
  let savedDoc = $state("");
  let savedLocations = $state.raw({});
  let savedRooms = $state.raw({});

  let viewportWidth = $state(0);
  let nextKey = 0;
  let focusKey = null;

  function documentOf(list) {
    return {
      sections: list.map((section) => ({
        kind: section.kind,
        title: section.title.trim(),
        text: section.kind === "text" ? section.text.trim() : "",
        items:
          section.kind === "fields"
            ? section.items
                .filter((item) => item.label.trim() || item.value.trim())
                .map((item) => ({ label: item.label.trim(), value: item.value.trim() }))
            : [],
      })),
    };
  }

  function locationPayload(location) {
    return {
      name: location.name.trim(),
      address: location.address.trim(),
      description: location.description.trim(),
      latitude: location.latitude,
      longitude: location.longitude,
    };
  }

  function roomPayload(room) {
    return {
      name: room.name.trim(),
      capacity: room.capacity,
      price: room.price,
      description: room.description.trim(),
    };
  }

  function apply(data) {
    lastData = data;
    sections = data.sections.map((section) => ({
      key: nextKey++,
      kind: section.kind,
      title: section.title,
      text: section.text,
      items: section.items.map((item) => ({ key: nextKey++, label: item.label, value: item.value })),
    }));
    locations = data.locations.map((location) => ({
      ...location,
      resources: location.resources.map((room) => ({ ...room })),
    }));
    maxChars = data.max_chars;

    savedDoc = JSON.stringify(documentOf(sections));
    savedLocations = Object.fromEntries(locations.map((l) => [l.id, JSON.stringify(locationPayload(l))]));
    savedRooms = Object.fromEntries(
      locations
        .flatMap((l) => l.resources)
        .map((room) => [room.id, { data: JSON.stringify(roomPayload(room)), active: room.is_active }]),
    );
  }

  async function load() {
    loading = true;
    loadError = "";
    try {
      const res = await fetch(`${API_BASE}/api/assistant-context`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      apply(await res.json());
    } catch {
      loadError = "Nie udało się pobrać bazy wiedzy asystenta.";
    } finally {
      loading = false;
    }
  }

  load();

  let currentDocument = $derived(documentOf(sections));
  let allRooms = $derived(locations.flatMap((location) => location.resources));
  let dirtyLocations = $derived(
    locations.filter((location) => JSON.stringify(locationPayload(location)) !== savedLocations[location.id]),
  );
  let dirtyRooms = $derived(allRooms.filter((room) => JSON.stringify(roomPayload(room)) !== savedRooms[room.id]?.data));
  let toggledRooms = $derived(allRooms.filter((room) => room.is_active !== savedRooms[room.id]?.active));
  let documentDirty = $derived(JSON.stringify(currentDocument) !== savedDoc);
  let dirty = $derived(
    documentDirty || dirtyLocations.length > 0 || dirtyRooms.length > 0 || toggledRooms.length > 0,
  );

  let usedChars = $derived(
    currentDocument.sections.reduce(
      (sum, section) =>
        sum +
        section.title.length +
        section.text.length +
        section.items.reduce((inner, item) => inner + item.label.length + item.value.length, 0),
      0,
    ),
  );
  let overLimit = $derived(usedChars > maxChars);

  // --- edycja układu kartki ---

  function addSection(kind) {
    if (sections.length >= MAX_SECTIONS) return;
    const key = nextKey++;
    focusKey = key;
    sections.push({
      key,
      kind,
      title: "",
      text: "",
      items: kind === "fields" ? [{ key: nextKey++, label: "", value: "" }] : [],
    });
  }

  function removeSection(index) {
    sections.splice(index, 1);
  }

  const firstExtraIndex = $derived(sections.findIndex((section) => section.kind !== "locations"));

  function moveSection(index, delta) {
    const target = index + delta;
    if (target < 0 || target >= sections.length) return;
    // Sekcja z obiektami zostaje na górze, oddzielona od dodatkowych informacji.
    if (sections[index].kind === "locations" || sections[target].kind === "locations") return;
    const [moved] = sections.splice(index, 1);
    sections.splice(target, 0, moved);
  }

  function addItem(section) {
    if (section.items.length >= MAX_ITEMS) return;
    const key = nextKey++;
    focusKey = key;
    section.items.push({ key, label: "", value: "" });
  }

  function removeItem(section, index) {
    section.items.splice(index, 1);
  }

  function addItemOnEnter(event, section) {
    if (event.key !== "Enter") return;
    event.preventDefault();
    addItem(section);
  }

  function discard() {
    if (lastData) apply(lastData);
    error = "";
  }

  // --- zapis ---

  function validate() {
    if (currentDocument.sections.some((section) => !section.title)) return "Każda sekcja musi mieć tytuł.";
    if (currentDocument.sections.some((section) => section.items.some((item) => !item.label))) {
      return "Każde wypełnione pole musi mieć nazwę.";
    }
    if (overLimit) return `Baza wiedzy jest za długa - skróć ją do ${maxChars} znaków.`;
    if (locations.some((location) => !location.name.trim())) return "Obiekt musi mieć nazwę.";
    for (const room of allRooms) {
      if (!room.name.trim()) return `Każdy element (${venue.resource_plural}) musi mieć nazwę.`;
      if (!Number.isInteger(room.capacity) || room.capacity < 1 || room.capacity > 20) {
        return `„${room.name}”: liczba osób musi być od 1 do 20.`;
      }
      if (typeof room.price !== "number" || room.price < 0 || room.price > 1000000) {
        return `„${room.name}”: podaj poprawną cenę.`;
      }
    }
    return "";
  }

  async function send(path, method, body) {
    const res = await fetch(`${API_BASE}${path}`, {
      method,
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }

  async function save() {
    if (saving || !dirty) return;
    savedFlash = false;
    clearTimeout(savedFlashTimeout);
    error = validate();
    if (error) return;

    saving = true;
    try {
      // Najpierw dane z bazy (obiekty, pokoje), na końcu kartka - jej odpowiedź zwraca już świeży stan całości.
      for (const location of dirtyLocations) {
        await send(`/api/locations/${location.id}`, "PUT", locationPayload(location));
      }
      for (const room of dirtyRooms) {
        await send(`/api/resources/${room.id}`, "PUT", roomPayload(room));
      }
      for (const room of toggledRooms) {
        await send(`/api/resources/${room.id}/active`, "PATCH", { is_active: room.is_active });
      }
      apply(await send("/api/assistant-context", "PUT", currentDocument));
      savedFlash = true;
      savedFlashTimeout = setTimeout(() => (savedFlash = false), 2500);
    } catch {
      error = "Nie udało się zapisać wszystkich zmian. Spróbuj ponownie.";
    } finally {
      saving = false;
    }
  }

  // --- drobne zachowania pól ---

  // Pole tekstowe rośnie razem z treścią, jak akapit na kartce. Parametr wymusza ponowny pomiar
  // po pokazaniu zakładki i po zmianie szerokości okna (ukryty element ma wysokość 0).
  function autosize(node) {
    const fit = () => {
      node.style.height = "auto";
      if (node.scrollHeight) node.style.height = `${node.scrollHeight}px`;
    };
    node.addEventListener("input", fit);
    requestAnimationFrame(fit);
    return {
      update: () => requestAnimationFrame(fit),
      destroy: () => node.removeEventListener("input", fit),
    };
  }

  // Świeżo dodana sekcja lub pole od razu dostaje kursor.
  function focusNew(node, key) {
    if (key !== focusKey) return;
    focusKey = null;
    node.focus();
  }

  onDestroy(() => clearTimeout(savedFlashTimeout));
</script>

<svelte:window bind:innerWidth={viewportWidth} />

<div class="context">
  {#if loading}
    <p class="muted">Ładowanie bazy wiedzy...</p>
  {:else if loadError}
    <div class="form-error">{loadError}</div>
    <button class="btn-outline" onclick={load}><i class="fa-solid fa-rotate-right"></i> Spróbuj ponownie</button>
  {:else}
    <article class="sheet">
      <header class="sheet-head">
        <span class="sheet-eyebrow">Dodatkowa baza wiedzy</span>
        <h2>Co wie wirtualny asystent</h2>
        <p>
          Z tych informacji korzysta każdy asystent, odpowiadając gościom w trakcie rozmowy. Na górze są obiekty i pokoje
          z bazy, niżej dodatkowe informacje, które uzupełniasz sam. Kliknij dowolny tekst, żeby go zmienić. Puste pola
          i sekcje są pomijane.
        </p>
      </header>

      {#each sections as section, index (section.key)}
        {#if index === firstExtraIndex}
          <div class="extras-divider">
            <h3 class="title-static">Dodatkowe informacje</h3>
            <p>
              To informacje spoza bazy obiektów i pokoi, które wpisujesz sam. Asystent używa ich razem z danymi powyżej,
              odpowiadając gościom.
            </p>
          </div>
        {/if}
        <section class="block">
          <div class="block-tools">
            {#if section.kind !== "locations"}
              <button type="button" class="tool" onclick={() => moveSection(index, -1)} disabled={index === 0 || sections[index - 1].kind === "locations"} title="Przesuń wyżej" aria-label="Przesuń sekcję wyżej">
                <i class="fa-solid fa-arrow-up"></i>
              </button>
              <button type="button" class="tool" onclick={() => moveSection(index, 1)} disabled={index === sections.length - 1} title="Przesuń niżej" aria-label="Przesuń sekcję niżej">
                <i class="fa-solid fa-arrow-down"></i>
              </button>
              <button type="button" class="tool tool-danger" onclick={() => removeSection(index)} title="Usuń sekcję" aria-label="Usuń sekcję">
                <i class="fa-solid fa-trash"></i>
              </button>
            {/if}
          </div>

          <div class="block-title">
            {#if section.kind === "locations"}
              <h3 class="title-static">Obsługiwane obiekty</h3>
              <span class="db-tag"><i class="fa-solid fa-database"></i> dane z bazy</span>
            {:else}
              <input
                class="ink title-input"
                type="text"
                maxlength="120"
                placeholder="Tytuł sekcji"
                aria-label="Tytuł sekcji"
                bind:value={section.title}
                use:focusNew={section.key}
              />
            {/if}
          </div>

          {#if section.kind === "locations"}
            {#if locations.length === 0}
              <p class="note">Nie masz jeszcze żadnego obiektu. Dodaj go w zakładce z obiektami, a pojawi się tutaj.</p>
            {/if}
            {#each locations as location (location.id)}
              <div class="location">
                <div class="location-name">
                  <i class="fa-solid fa-building"></i>
                  <input class="ink" type="text" maxlength="255" placeholder="Nazwa obiektu" aria-label="Nazwa obiektu" bind:value={location.name} />
                </div>
                <div class="line">
                  <span class="line-label">Adres</span>
                  <input class="ink" type="text" maxlength="255" placeholder="uzupełnij" aria-label={`Adres obiektu ${location.name}`} bind:value={location.address} />
                </div>
                <div class="line">
                  <span class="line-label">Opis</span>
                  <textarea
                    class="ink"
                    rows="1"
                    maxlength="500"
                    placeholder="uzupełnij"
                    aria-label={`Opis obiektu ${location.name}`}
                    bind:value={location.description}
                    use:autosize={[active, viewportWidth]}
                  ></textarea>
                </div>

                {#if location.resources.length === 0}
                  <p class="note">Ten lokal nie ma jeszcze pozycji: {venue.resource_plural}.</p>
                {:else}
                  <div class="rooms">
                    <div class="room room-head" aria-hidden="true">
                      <span></span>
                      <span>{capitalize(venue.resource_singular)}</span>
                      <span>{venue.uses_party_size ? "Osób" : ""}</span>
                      <span>{venue.resource_has_price ? "Cena za noc" : ""}</span>
                      <span>{venue.type === "accommodation" ? "Udogodnienia" : "Opis"}</span>
                    </div>
                    {#each location.resources as room (room.id)}
                      <div class="room" class:room-hidden={!room.is_active}>
                        <button
                          type="button"
                          class="eye"
                          aria-pressed={room.is_active}
                          title={room.is_active ? "Asystent widzi tę pozycję - kliknij, aby ukryć" : "Ukryte przed asystentem - kliknij, aby pokazać"}
                          aria-label={`${room.is_active ? "Ukryj" : "Pokaż"}: ${room.name}`}
                          onclick={() => (room.is_active = !room.is_active)}
                        >
                          <i class="fa-solid {room.is_active ? 'fa-eye' : 'fa-eye-slash'}"></i>
                        </button>
                        <input class="ink room-name" type="text" maxlength="255" placeholder="Nazwa" aria-label="Nazwa" bind:value={room.name} />
                        <!-- Kolumny niepasujące do typu lokali zostają puste - siatka tabeli się nie rozjeżdża. -->
                        {#if venue.uses_party_size}
                          <input class="ink num" type="number" min="1" max="20" step="1" aria-label={`Liczba osób, ${room.name}`} bind:value={room.capacity} />
                        {:else}
                          <span></span>
                        {/if}
                        {#if venue.resource_has_price}
                          <span class="money">
                            <input class="ink num" type="number" min="0" max="1000000" step="any" aria-label={`Cena za noc, ${room.name}`} bind:value={room.price} />
                            <span class="unit">zł</span>
                          </span>
                        {:else}
                          <span></span>
                        {/if}
                        <input class="ink room-amenities" type="text" maxlength="500" placeholder="brak" aria-label={`Opis, ${room.name}`} bind:value={room.description} />
                      </div>
                    {/each}
                  </div>
                {/if}
              </div>
            {/each}
            {#if locations.length > 0}
              <p class="note">
                <i class="fa-solid fa-circle-info"></i>
                Zmiany w tej sekcji zapisują się w danych obiektów. Pokój z przekreślonym okiem jest ukryty przed
                asystentami i osobami sprzątającymi. Nowe obiekty i pokoje dodasz w zakładce z obiektami.
              </p>
            {/if}

          {:else if section.kind === "fields"}
            {#each section.items as item, itemIndex (item.key)}
              <div class="line">
                <input
                  class="ink line-label"
                  type="text"
                  maxlength="80"
                  placeholder="Nazwa pola"
                  aria-label="Nazwa pola"
                  bind:value={item.label}
                  use:focusNew={item.key}
                />
                <input
                  class="ink"
                  type="text"
                  maxlength="300"
                  placeholder="uzupełnij"
                  aria-label={`Wartość pola ${item.label}`}
                  bind:value={item.value}
                  onkeydown={(event) => addItemOnEnter(event, section)}
                />
                <button type="button" class="tool tool-danger line-remove" onclick={() => removeItem(section, itemIndex)} title="Usuń pole" aria-label={`Usuń pole ${item.label}`}>
                  <i class="fa-solid fa-xmark"></i>
                </button>
              </div>
            {/each}
            {#if section.items.length < MAX_ITEMS}
              <button type="button" class="add-line" onclick={() => addItem(section)}>
                <i class="fa-solid fa-plus"></i> Dodaj pole
              </button>
            {/if}

          {:else}
            <textarea
              class="ink paragraph"
              rows="2"
              maxlength="3000"
              placeholder="Napisz, co asystent powinien wiedzieć, np. zasady anulowania rezerwacji albo jak dojechać."
              aria-label={`Treść sekcji ${section.title}`}
              bind:value={section.text}
              use:autosize={[active, viewportWidth]}
            ></textarea>
          {/if}
        </section>
      {/each}

      {#if sections.length < MAX_SECTIONS}
        <div class="add-section">
          <span>Dodaj sekcję:</span>
          <button type="button" class="add-btn" onclick={() => addSection("fields")}>
            <i class="fa-solid fa-list-ul"></i> z polami
          </button>
          <button type="button" class="add-btn" onclick={() => addSection("text")}>
            <i class="fa-solid fa-align-left"></i> z tekstem
          </button>
        </div>
      {/if}

      <footer class="sheet-foot">
        Poza tą bazą wiedzy asystent zawsze dostaje stałe zasady prowadzenia rozmowy i przyjmowania rezerwacji oraz
        własny styl ustawiony w konfiguracji asystenta.
      </footer>
    </article>

    {#if error}<div class="form-error">{error}</div>{/if}

    <div class="save-bar" class:dirty>
      <span class="save-state">
        {#if savedFlash}
          <i class="fa-solid fa-circle-check ok"></i> Zapisano zmiany
        {:else if dirty}
          <i class="fa-solid fa-circle dirty-dot"></i> Masz niezapisane zmiany
        {:else}
          Wszystkie zmiany zapisane
        {/if}
        <span class="counter" class:over={overLimit}>{usedChars} / {maxChars} znaków</span>
      </span>
      <div class="save-actions">
        {#if dirty}
          <button class="btn-outline" onclick={discard} disabled={saving}>Odrzuć</button>
        {/if}
        <button class="btn-primary" onclick={save} disabled={!dirty || saving}>
          {saving ? "Zapisywanie..." : "Zapisz zmiany"}
        </button>
      </div>
    </div>
  {/if}
</div>

<style>
  .context {
    --paper-edge: var(--border);
    --paper-rule: var(--border-soft);
    --paper-ink: var(--text-dark);
    --paper-muted: var(--text-400);
    --paper-focus: var(--pink-soft);
  }

  .muted {
    color: var(--text-500);
  }

  /* --- dokument --- */

  .sheet {
    max-width: 920px;
    margin: 0 auto;
    padding: 36px 40px 32px;
    color: var(--paper-ink);
    background: var(--surface);
    border: 1px solid var(--paper-edge);
    border-radius: 16px;
  }

  .sheet-head {
    padding-bottom: 20px;
    margin-bottom: 4px;
    border-bottom: 1px solid var(--paper-edge);
  }

  .sheet-eyebrow {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 1.2px;
    color: var(--pink);
  }

  .sheet-head h2 {
    font-size: 28px;
    font-weight: 700;
    letter-spacing: -0.4px;
    line-height: 1.2;
    margin: 4px 0 8px;
    text-wrap: balance;
  }

  .sheet-head p {
    font-size: 14px;
    line-height: 1.6;
    color: var(--paper-muted);
    max-width: 62ch;
  }

  /* --- sekcje --- */

  .block {
    position: relative;
    padding: 24px 0 22px;
    border-bottom: 1px solid var(--paper-rule);
  }

  .block-title {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 10px;
    /* miejsce na narzędzia sekcji w prawym górnym rogu */
    padding-right: 108px;
  }

  .title-input {
    flex: 1;
    min-width: 0;
    font-size: 19px;
    font-weight: 700;
  }

  .title-static {
    flex: 1;
    min-width: 0;
    margin: 0;
    font-size: 19px;
    font-weight: 700;
  }

  .db-tag {
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--paper-muted);
    border: 1px solid var(--paper-edge);
    border-radius: 999px;
    padding: 4px 10px;
  }

  .block-tools {
    position: absolute;
    top: 24px;
    right: 0;
    display: flex;
    gap: 2px;
    opacity: 0;
    transition: opacity 0.15s ease;
  }

  .block:hover .block-tools,
  .block:focus-within .block-tools {
    opacity: 1;
  }

  .tool {
    width: 30px;
    height: 30px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: none;
    border: none;
    border-radius: 8px;
    color: var(--paper-muted);
    font-size: 12px;
    cursor: pointer;
    transition: background-color 0.15s ease, color 0.15s ease;
  }

  .tool:hover:not(:disabled) {
    background: var(--paper-focus);
    color: var(--pink);
  }

  .tool-danger:hover:not(:disabled) {
    color: var(--pink-text);
  }

  .tool:disabled {
    opacity: 0.3;
    cursor: default;
  }

  /* --- „atrament”: pola wyglądające jak tekst na kartce --- */

  .ink {
    width: 100%;
    min-width: 0;
    padding: 5px 6px;
    margin: 0 -6px;
    background: transparent;
    border: none;
    border-bottom: 1px dashed transparent;
    border-radius: 4px 4px 0 0;
    color: inherit;
    font-family: inherit;
    font-size: 15px;
    line-height: 1.55;
    transition: background-color 0.15s ease, border-color 0.15s ease;
  }

  .ink::placeholder {
    color: var(--paper-muted);
    font-style: italic;
    opacity: 0.75;
  }

  .ink:hover {
    border-bottom-color: var(--paper-muted);
  }

  .ink:focus {
    outline: none;
    background: var(--paper-focus);
    border-bottom: 1px solid var(--pink);
  }

  textarea.ink {
    display: block;
    resize: none;
    overflow: hidden;
  }

  .paragraph {
    min-height: 58px;
  }

  /* --- wiersz: nazwa pola + wartość --- */

  .line {
    display: grid;
    grid-template-columns: 170px minmax(0, 1fr) auto;
    align-items: start;
    column-gap: 18px;
  }

  .line-label {
    font-weight: 600;
    color: var(--paper-muted);
  }

  span.line-label {
    padding: 5px 0;
    font-size: 15px;
    line-height: 1.55;
  }

  input.line-label::placeholder {
    font-weight: 400;
  }

  .line-remove {
    margin-top: 2px;
    opacity: 0;
  }

  .line:hover .line-remove,
  .line:focus-within .line-remove {
    opacity: 1;
  }

  .add-line {
    margin-top: 8px;
    background: none;
    border: none;
    padding: 4px 0;
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    color: var(--paper-muted);
    cursor: pointer;
  }

  .add-line:hover {
    color: var(--pink);
  }

  .add-line i {
    font-size: 11px;
    margin-right: 4px;
  }

  .note {
    margin-top: 14px;
    font-size: 12.5px;
    line-height: 1.6;
    color: var(--paper-muted);
  }

  .note i {
    margin-right: 4px;
  }

  /* --- obiekty i pokoje z bazy --- */

  .location {
    padding: 14px 0 18px;
  }

  .location + .location {
    border-top: 1px dashed var(--paper-edge);
  }

  .location-name {
    display: flex;
    align-items: center;
    gap: 12px;
    margin-bottom: 2px;
  }

  .location-name i {
    color: var(--pink);
    font-size: 14px;
  }

  .location-name .ink {
    font-size: 17px;
    font-weight: 700;
  }

  .rooms {
    margin-top: 12px;
    border-top: 1px solid var(--paper-rule);
  }

  .room {
    display: grid;
    grid-template-columns: 30px minmax(0, 1.3fr) 64px 118px minmax(0, 2fr);
    align-items: center;
    column-gap: 18px;
    padding: 3px 0;
    border-bottom: 1px solid var(--paper-rule);
  }

  .room-head {
    padding: 8px 0;
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--paper-muted);
  }

  .room-name {
    font-weight: 600;
  }

  .num {
    font-variant-numeric: tabular-nums;
  }

  .money {
    display: flex;
    align-items: baseline;
    gap: 6px;
  }

  .unit {
    font-size: 13px;
    color: var(--paper-muted);
  }

  .eye {
    width: 30px;
    height: 30px;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    background: none;
    border: none;
    border-radius: 8px;
    color: var(--pink);
    font-size: 13px;
    cursor: pointer;
  }

  .eye:hover {
    background: var(--paper-focus);
  }

  .room-hidden .eye {
    color: var(--paper-muted);
  }

  .room-hidden .ink,
  .room-hidden .unit {
    opacity: 0.5;
  }

  .room-hidden .room-name {
    text-decoration: line-through;
  }

  /* --- dodawanie sekcji i stopka --- */

  .add-section {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 10px;
    padding: 22px 0 6px;
    font-size: 13px;
    font-weight: 600;
    color: var(--paper-muted);
  }

  .add-btn {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: transparent;
    border: 1px dashed var(--paper-muted);
    border-radius: 999px;
    padding: 7px 14px;
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    color: var(--paper-ink);
    cursor: pointer;
    transition: border-color 0.15s ease, color 0.15s ease, background-color 0.15s ease;
  }

  .add-btn:hover {
    border-color: var(--pink);
    color: var(--pink);
    background: var(--paper-focus);
  }

  .add-btn i {
    font-size: 11px;
  }

  .extras-divider {
    margin-top: 34px;
    padding: 22px 0 0;
    border-top: 2px solid var(--paper-rule);
  }

  .extras-divider p {
    margin: 8px 0 0;
    font-size: 13px;
    line-height: 1.6;
    color: var(--paper-muted);
    max-width: 70ch;
  }

  .sheet-foot {
    margin-top: 22px;
    font-size: 12.5px;
    line-height: 1.6;
    color: var(--paper-muted);
    max-width: 70ch;
  }

  /* --- pasek zapisu (jak w konfiguracji asystenta) --- */

  .save-bar {
    position: sticky;
    bottom: 12px;
    z-index: 5;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 14px;
    flex-wrap: wrap;
    max-width: 920px;
    margin: 26px auto 0;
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

  .counter {
    margin-left: 12px;
    font-size: 12.5px;
    font-variant-numeric: tabular-nums;
    color: var(--text-300);
  }

  .counter.over {
    color: var(--pink-text);
    font-weight: 700;
  }

  .save-actions {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
  }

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

  .btn-primary:disabled,
  .btn-outline:disabled {
    opacity: 0.55;
    cursor: not-allowed;
  }

  .form-error {
    max-width: 920px;
    margin: 18px auto 0;
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 14px;
  }

  /* --- ekrany dotykowe: narzędzia zawsze widoczne --- */

  @media (hover: none) {
    .block-tools,
    .line-remove {
      opacity: 1;
    }
  }

  /* --- węższe ekrany --- */

  @media (max-width: 760px) {
    .sheet {
      padding: 24px 18px;
    }

    .sheet-head h2 {
      font-size: 23px;
    }

    .block-title {
      flex-wrap: wrap;
      padding-right: 0;
      padding-top: 30px;
    }

    .block-tools {
      top: 18px;
    }

    .line {
      grid-template-columns: minmax(0, 1fr) auto;
      padding: 4px 0;
    }

    .line > .line-label {
      grid-column: 1 / -1;
      padding-bottom: 0;
      font-size: 12.5px;
    }

    .room-head {
      display: none;
    }

    .room {
      grid-template-columns: 30px minmax(0, 1fr) 64px 110px;
      padding: 8px 0;
    }

    .room-amenities {
      grid-column: 2 / -1;
    }
  }

  /* Globalna reguła 16px dla pól na telefonie (app.css) nie może spłaszczyć nagłówków pisanych „atramentem”. */
  @media (max-width: 768px) {
    .title-input {
      font-size: 19px !important;
    }

    .location-name .ink {
      font-size: 17px !important;
    }
  }

  @media (max-width: 640px) {
    .sheet {
      padding: 20px 14px;
      border-radius: 14px;
    }

    .tool,
    .eye {
      width: 34px;
      height: 34px;
    }

    .block-tools {
      top: 14px;
    }

    .block-title {
      padding-top: 32px;
    }

    /* Pokój: nazwa w całym wierszu, pod nią liczba osób i cena, na końcu udogodnienia. */
    .room {
      grid-template-columns: 34px 56px minmax(0, 1fr);
      column-gap: 10px;
    }

    .room-name {
      grid-column: 2 / -1;
    }

    .room > .num {
      grid-column: 2;
    }

    .money .ink {
      width: 84px;
    }

    .add-section {
      gap: 8px;
    }

    .add-btn {
      padding: 9px 14px;
    }

    .save-bar {
      bottom: 8px;
      gap: 8px;
      margin-top: 18px;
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

    .save-actions .btn-primary {
      flex: 1;
      padding: 11px 14px;
    }

    .save-actions .btn-outline {
      padding: 11px 14px;
    }
  }
</style>
