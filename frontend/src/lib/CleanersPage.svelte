<script>
  import { slide } from "svelte/transition";
  import { API_BASE } from "./api.js";
  import { capitalizeName } from "./format.js";

  let { onBack } = $props();

  let cleaners = $state([]);
  let locations = $state([]);
  let loading = $state(true);
  let loadError = $state("");

  async function load() {
    try {
      const [cleanersRes, locationsRes] = await Promise.all([
        fetch(`${API_BASE}/api/cleaners`, { credentials: "include" }),
        fetch(`${API_BASE}/api/locations`, { credentials: "include" }),
      ]);
      if (!cleanersRes.ok || !locationsRes.ok) {
        loadError = "Nie udało się pobrać danych.";
        return;
      }
      cleaners = await cleanersRes.json();
      locations = await locationsRes.json();
    } catch {
      loadError = "Nie udało się połączyć z serwerem.";
    } finally {
      loading = false;
    }
  }

  load();

  let locationName = $derived(new Map(locations.map((location) => [location.id, location.name])));

  function scopeSummary(cleaner) {
    if (cleaner.all_locations) return "Wszystkie budynki";
    return cleaner.location_ids.map((id) => locationName.get(id) ?? `#${id}`).join(", ");
  }

  // ---------------------------------------------------------------------
  // Edycja zakresu budynków (jedna osoba naraz)
  // ---------------------------------------------------------------------

  let editingId = $state(null);
  let draftAll = $state(true);
  let draftIds = $state(new Set());
  let saveError = $state("");
  let saving = $state(false);

  function startEdit(cleaner) {
    editingId = cleaner.id;
    draftAll = cleaner.all_locations;
    draftIds = new Set(cleaner.location_ids);
    saveError = "";
  }

  function cancelEdit() {
    editingId = null;
  }

  function toggleLocation(id) {
    const next = new Set(draftIds);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    draftIds = next;
  }

  async function save(cleaner) {
    saveError = "";
    if (!draftAll && draftIds.size === 0) {
      saveError = "Zaznacz co najmniej jeden budynek albo wybierz „Wszystkie budynki”.";
      return;
    }

    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/cleaners/${cleaner.id}/locations`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ all_locations: draftAll, location_ids: draftAll ? [] : [...draftIds] }),
      });
      if (!res.ok) {
        saveError = "Nie udało się zapisać zmian.";
        return;
      }
      const updated = await res.json();
      cleaners = cleaners.map((item) => (item.id === updated.id ? updated : item));
      editingId = null;
    } catch {
      saveError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }
</script>

<div class="cleaners-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <h1>Serwis <span class="highlight">sprzątający</span></h1>
    <p>Zdecyduj, które Twoje budynki sprząta każda z osób. Domyślnie każda osoba widzi wszystkie budynki.</p>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <div class="form-error">{loadError}</div>
  {:else if cleaners.length === 0}
    <div class="empty-state">
      <i class="fa-solid fa-broom"></i>
      <p>Do Twojego konta nie jest jeszcze przypisana żadna osoba sprzątająca.</p>
      <p class="small">Konta serwisu sprzątającego tworzy i przypisuje administrator systemu.</p>
    </div>
  {:else}
    <div class="cleaner-list">
      {#each cleaners as cleaner (cleaner.id)}
        <article class="cleaner-card" class:editing={editingId === cleaner.id}>
          <div class="cleaner-top">
            <div>
              <h2>{capitalizeName(cleaner.full_name) || cleaner.email}</h2>
              <span class="muted small">{cleaner.email}</span>
            </div>
            {#if editingId !== cleaner.id}
              <button type="button" class="btn-secondary" onclick={() => startEdit(cleaner)}>
                <i class="fa-solid fa-pen"></i> Zmień budynki
              </button>
            {/if}
          </div>

          {#if editingId !== cleaner.id}
            <p class="scope">
              <i class="fa-solid fa-location-dot"></i>
              <span class:scope-all={cleaner.all_locations}>{scopeSummary(cleaner)}</span>
            </p>
          {:else}
            <div class="editor" transition:slide={{ duration: 200 }}>
              {#if saveError}<div class="form-error">{saveError}</div>{/if}

              <label class="option">
                <input type="radio" name={`scope-${cleaner.id}`} checked={draftAll} onchange={() => (draftAll = true)} />
                <span>
                  <strong>Wszystkie budynki</strong>
                  <span class="muted small">Także te, które dodasz w przyszłości.</span>
                </span>
              </label>
              <label class="option">
                <input type="radio" name={`scope-${cleaner.id}`} checked={!draftAll} onchange={() => (draftAll = false)} />
                <span><strong>Tylko wybrane budynki</strong></span>
              </label>

              {#if !draftAll}
                <div class="location-checks" transition:slide={{ duration: 180 }}>
                  {#each locations as location (location.id)}
                    <label class="check">
                      <input
                        type="checkbox"
                        checked={draftIds.has(location.id)}
                        onchange={() => toggleLocation(location.id)}
                      />
                      <span>
                        {location.name}
                        {#if location.address}<span class="muted small">{location.address}</span>{/if}
                      </span>
                    </label>
                  {/each}
                </div>
              {/if}

              <div class="form-actions">
                <button type="button" class="btn-primary" disabled={saving} onclick={() => save(cleaner)}>
                  {saving ? "Zapisywanie..." : "Zapisz"}
                </button>
                <button type="button" class="btn-secondary" onclick={cancelEdit}>Anuluj</button>
              </div>
            </div>
          {/if}
        </article>
      {/each}
    </div>
  {/if}
</div>

<style>
  .cleaners-page {
    width: 100%;
    max-width: 960px;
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
    margin-bottom: 24px;
    transition: color 0.2s;
  }

  .back-link:hover {
    color: var(--pink);
  }

  .page-header {
    margin-bottom: 28px;
  }

  .page-header h1 {
    font-size: 34px;
    font-weight: 700;
    margin-bottom: 8px;
  }

  .page-header p,
  .muted {
    color: var(--text-500);
  }

  .small {
    font-size: 13px;
  }

  .cleaner-list {
    display: flex;
    flex-direction: column;
    gap: 16px;
  }

  .cleaner-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
    transition: border-color 0.2s ease;
  }

  .cleaner-card.editing {
    border-color: var(--pink);
  }

  .cleaner-top {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
  }

  .cleaner-top h2 {
    font-size: 17px;
    font-weight: 700;
  }

  .scope {
    display: flex;
    align-items: baseline;
    gap: 8px;
    margin-top: 12px;
    font-size: 14px;
    color: var(--text-800);
  }

  .scope i {
    color: var(--pink);
    font-size: 12px;
  }

  .scope-all {
    font-weight: 600;
  }

  .editor {
    display: flex;
    flex-direction: column;
    gap: 10px;
    margin-top: 16px;
    padding-top: 16px;
    border-top: 1px solid var(--border-soft);
  }

  .option,
  .check {
    display: flex;
    align-items: flex-start;
    gap: 10px;
    font-size: 14px;
    cursor: pointer;
  }

  .option > span,
  .check > span {
    display: flex;
    flex-direction: column;
  }

  .option input,
  .check input {
    margin-top: 4px;
    accent-color: var(--pink);
  }

  .location-checks {
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(240px, 1fr));
    gap: 10px 20px;
    margin-left: 24px;
    padding: 14px 16px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
  }

  .form-actions {
    display: flex;
    gap: 10px;
    margin-top: 6px;
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 10px 22px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.2s ease;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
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
    border-radius: 6px;
    padding: 10px 18px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
  }

  .btn-secondary:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .empty-state {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 10px;
    padding: 56px 20px;
    text-align: center;
    background: var(--surface);
    border: 1px dashed var(--border-gray);
    border-radius: 12px;
    color: var(--text-500);
  }

  .empty-state i {
    font-size: 28px;
    color: var(--text-100);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 14px;
  }

  @media (max-width: 640px) {
    .back-link {
      margin-bottom: 16px;
    }

    .page-header {
      margin-bottom: 20px;
    }

    .page-header h1 {
      font-size: 26px;
      line-height: 1.25;
    }

    .page-header p {
      font-size: 15px;
    }

    .cleaner-list {
      gap: 12px;
    }

    .cleaner-card {
      padding: 16px;
    }

    .cleaner-top {
      gap: 12px;
    }

    .cleaner-top > div {
      min-width: 0;
      overflow-wrap: anywhere;
    }

    .cleaner-top .btn-secondary {
      width: 100%;
      justify-content: center;
      padding: 12px 18px;
    }

    .scope {
      overflow-wrap: anywhere;
    }

    .option,
    .check {
      padding: 4px 0;
    }

    .location-checks {
      grid-template-columns: minmax(0, 1fr);
      margin-left: 0;
      padding: 12px 14px;
    }

    .form-actions > * {
      flex: 1;
      justify-content: center;
      padding: 13px 16px;
    }
  }
</style>
