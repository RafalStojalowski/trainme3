<script>
  // Pole adresu z podpowiedziami podczas pisania. Korzysta z Photon (https://photon.komoot.io) -
  // darmowej, niewymagającej klucza wyszukiwarki opartej o dane OpenStreetMap. Każdy wynik ma
  // współrzędne, więc wybór podpowiedzi od razu zamienia adres na szerokość i długość geograficzną.
  // (Publiczny Nominatim odpada: jego regulamin zabrania podpowiedzi w trakcie pisania.)

  let { id, value = $bindable(""), placeholder = "", onSelect } = $props();

  const SEARCH_URL = "https://photon.komoot.io/api/";
  const MIN_QUERY_LENGTH = 3;
  const DEBOUNCE_MS = 350;
  // Wyniki bliżej środka Polski są wyżej, ale wyszukiwanie nie jest ograniczone do Polski.
  const BIAS = { lat: 52.05, lon: 19.48 };

  let suggestions = $state([]);
  let open = $state(false);
  let activeIndex = $state(-1);
  let searching = $state(false);
  let failed = $state(false);

  let debounceTimer;
  let abortController;
  // Tekst ostatnio wybranej podpowiedzi - żeby jej wstawienie nie uruchamiało kolejnego wyszukiwania.
  let selectedText = "";

  function describe(feature) {
    const p = feature.properties;
    const street = p.street ? `${p.street}${p.housenumber ? ` ${p.housenumber}` : ""}` : "";
    const town = p.city || p.town || p.village || (p.type === "city" ? p.name : "") || p.county || "";
    const townLine = [p.postcode, town].filter(Boolean).join(" ");
    // Nazwa własna (hotel, osiedle) jest podpowiedzią, ale do pola trafia adres pocztowy.
    const hasOwnName = p.name && p.name !== p.street && p.name !== town;

    const parts = [street || (hasOwnName ? p.name : ""), townLine];
    if (p.countrycode && p.countrycode !== "PL") parts.push(p.country);
    const address = parts.filter(Boolean).join(", ");

    const [lng, lat] = feature.geometry.coordinates;
    return {
      address,
      title: hasOwnName && street ? p.name : parts[0] || townLine,
      subtitle: hasOwnName && street ? address : [townLine, p.state].filter(Boolean).join(", "),
      lat: Number(lat.toFixed(6)),
      lng: Number(lng.toFixed(6)),
    };
  }

  async function search(query) {
    abortController?.abort();
    abortController = new AbortController();
    searching = true;
    failed = false;
    try {
      const params = new URLSearchParams({ q: query, limit: "6", lat: String(BIAS.lat), lon: String(BIAS.lon) });
      const res = await fetch(`${SEARCH_URL}?${params}`, { signal: abortController.signal });
      if (!res.ok) throw new Error(String(res.status));
      const data = await res.json();

      const seen = new Set();
      suggestions = data.features
        .map(describe)
        .filter((item) => item.address && !seen.has(item.address) && seen.add(item.address));
      activeIndex = -1;
      open = true;
    } catch (error) {
      if (error.name === "AbortError") return;
      suggestions = [];
      failed = true;
      open = true;
    } finally {
      searching = false;
    }
  }

  function handleInput() {
    clearTimeout(debounceTimer);
    const query = value.trim();
    if (query.length < MIN_QUERY_LENGTH || query === selectedText) {
      abortController?.abort();
      suggestions = [];
      open = false;
      return;
    }
    debounceTimer = setTimeout(() => search(query), DEBOUNCE_MS);
  }

  function choose(item) {
    clearTimeout(debounceTimer);
    abortController?.abort();
    selectedText = item.address;
    value = item.address;
    open = false;
    suggestions = [];
    onSelect?.(item);
  }

  function handleKeydown(event) {
    if (!open || suggestions.length === 0) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      activeIndex = (activeIndex + 1) % suggestions.length;
    } else if (event.key === "ArrowUp") {
      event.preventDefault();
      activeIndex = (activeIndex - 1 + suggestions.length) % suggestions.length;
    } else if (event.key === "Enter") {
      event.preventDefault();
      choose(suggestions[Math.max(activeIndex, 0)]);
    } else if (event.key === "Escape") {
      event.stopPropagation();
      open = false;
    }
  }

  function handleBlur() {
    // Krótkie opóźnienie, żeby kliknięcie w podpowiedź zdążyło się wykonać przed zamknięciem listy.
    setTimeout(() => (open = false), 150);
  }

  $effect(() => () => {
    clearTimeout(debounceTimer);
    abortController?.abort();
  });
</script>

<div class="address-autocomplete">
  <input
    {id}
    type="text"
    {placeholder}
    bind:value
    oninput={handleInput}
    onkeydown={handleKeydown}
    onfocus={() => (open = suggestions.length > 0)}
    onblur={handleBlur}
    autocomplete="off"
    role="combobox"
    aria-autocomplete="list"
    aria-expanded={open}
    aria-controls={`${id}-suggestions`}
    aria-activedescendant={activeIndex >= 0 ? `${id}-option-${activeIndex}` : undefined}
  />
  {#if searching}
    <i class="fa-solid fa-spinner fa-spin search-spinner" aria-hidden="true"></i>
  {/if}

  {#if open}
    <div class="suggestions" id={`${id}-suggestions`} role="listbox">
      {#each suggestions as item, index (item.address)}
        <button
          type="button"
          class="suggestion"
          class:active={index === activeIndex}
          id={`${id}-option-${index}`}
          role="option"
          aria-selected={index === activeIndex}
          onmousedown={(event) => event.preventDefault()}
          onclick={() => choose(item)}
        >
          <i class="fa-solid fa-location-dot" aria-hidden="true"></i>
          <span>
            <span class="suggestion-title">{item.title}</span>
            {#if item.subtitle}<span class="suggestion-subtitle">{item.subtitle}</span>{/if}
          </span>
        </button>
      {:else}
        <p class="suggestions-empty">
          {failed ? "Wyszukiwarka adresów jest chwilowo niedostępna." : "Nie znaleziono takiego adresu."}
        </p>
      {/each}
      <p class="suggestions-credit">Wyniki: Photon · © OpenStreetMap</p>
    </div>
  {/if}
</div>

<style>
  .address-autocomplete {
    position: relative;
  }

  input {
    width: 100%;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    padding: 9px 34px 9px 12px;
    font-size: 13.5px;
    font-family: inherit;
    color: var(--text-dark);
    outline: none;
    transition: border-color 0.2s ease;
  }

  input:focus {
    border-color: var(--pink);
  }

  .search-spinner {
    position: absolute;
    top: 12px;
    right: 12px;
    font-size: 13px;
    color: var(--text-300);
  }

  .suggestions {
    position: absolute;
    top: calc(100% + 6px);
    left: 0;
    right: 0;
    z-index: 1200;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.12);
    padding: 6px;
    max-height: 320px;
    overflow-y: auto;
    text-align: left;
  }

  .suggestion {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    width: 100%;
    background: none;
    border: none;
    border-radius: 8px;
    padding: 9px 10px;
    font-family: inherit;
    text-align: left;
    cursor: pointer;
  }

  .suggestion:hover,
  .suggestion.active {
    background: var(--pink-soft);
  }

  .suggestion i {
    color: var(--pink);
    font-size: 12px;
    margin-top: 4px;
  }

  .suggestion > span {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  .suggestion-title {
    font-size: 13.5px;
    font-weight: 600;
    color: var(--text-dark);
  }

  .suggestion-subtitle {
    font-size: 12px;
    color: var(--text-450);
  }

  .suggestions-empty {
    padding: 10px;
    font-size: 13px;
    color: var(--text-450);
  }

  .suggestions-credit {
    padding: 6px 10px 2px;
    font-size: 10.5px;
    color: var(--text-250);
    text-align: right;
  }

  @media (max-width: 640px) {
    input {
      padding: 12px 34px 12px 12px;
    }

    .search-spinner {
      top: 16px;
    }

    .suggestions {
      max-height: 260px;
    }

    .suggestion {
      padding: 12px 10px;
    }
  }
</style>
