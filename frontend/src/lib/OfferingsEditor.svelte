<script>
  import { slide } from "svelte/transition";
  import { API_BASE } from "./api.js";
  import OwnerOnly from "./OwnerOnly.svelte";

  // Usługi lokalu (punkty usługowe, gabinety): nazwa, czas trwania, cena i kto je wykonuje.
  let { locationId, resources = [], venue } = $props();

  let offerings = $state([]);
  let loading = $state(true);
  let loadError = $state("");
  let editingId = $state(null); // null = brak edycji, "new" = nowa usługa
  let form = $state(null);
  let saving = $state(false);
  let formError = $state("");
  let formEl = $state();

  // Otwarty formularz bywa poniżej widocznej części kolumny - przewijamy do niego, żeby „Zapisz” było pod ręką.
  $effect(() => {
    if (editingId === null || !formEl) return;
    const el = formEl;
    setTimeout(() => el.scrollIntoView({ block: "nearest", behavior: "smooth" }), 180);
  });

  async function load(id) {
    loading = true;
    try {
      const res = await fetch(`${API_BASE}/api/locations/${id}/offerings`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      offerings = await res.json();
      loadError = "";
    } catch {
      loadError = "Nie udało się wczytać usług.";
    } finally {
      loading = false;
    }
  }

  $effect(() => {
    editingId = null;
    load(locationId);
  });

  let namesById = $derived(Object.fromEntries(resources.map((r) => [r.id, r.name])));

  function performers(offering) {
    if (!offering.resource_ids.length) return `każdy: ${venue.resource_plural}`;
    return offering.resource_ids.map((id) => namesById[id] ?? "?").join(", ");
  }

  function startNew() {
    form = { name: "", description: "", duration_minutes: 30, price: 0, is_active: true, resource_ids: [] };
    formError = "";
    editingId = "new";
  }

  function startEdit(offering) {
    form = { ...offering, resource_ids: [...offering.resource_ids] };
    formError = "";
    editingId = offering.id;
  }

  function toggleResource(id) {
    form.resource_ids = form.resource_ids.includes(id)
      ? form.resource_ids.filter((item) => item !== id)
      : [...form.resource_ids, id];
  }

  function validate() {
    if (!form.name.trim()) return "Podaj nazwę usługi.";
    const minutes = Number(form.duration_minutes);
    if (!Number.isInteger(minutes) || minutes < 5 || minutes > 480) return "Czas trwania: od 5 do 480 minut.";
    const price = Number(form.price);
    if (!Number.isFinite(price) || price < 0 || price > 1000000) return "Podaj poprawną cenę.";
    return "";
  }

  async function save() {
    formError = validate();
    if (formError) return;
    saving = true;
    const isNew = editingId === "new";
    try {
      const res = await fetch(
        isNew ? `${API_BASE}/api/locations/${locationId}/offerings` : `${API_BASE}/api/offerings/${editingId}`,
        {
          method: isNew ? "POST" : "PUT",
          credentials: "include",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            name: form.name.trim(),
            description: form.description.trim(),
            duration_minutes: Number(form.duration_minutes),
            price: Number(form.price),
            is_active: form.is_active,
            resource_ids: form.resource_ids,
          }),
        },
      );
      if (!res.ok) {
        formError = "Nie udało się zapisać usługi. Sprawdź pola formularza.";
        return;
      }
      const saved = await res.json();
      offerings = isNew ? [...offerings, saved] : offerings.map((o) => (o.id === saved.id ? saved : o));
      editingId = null;
    } catch {
      formError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }

  async function remove(offering) {
    if (!confirm(`Usunąć usługę „${offering.name}”? Istniejące rezerwacje zostaną, ale bez nazwy usługi.`)) return;
    try {
      const res = await fetch(`${API_BASE}/api/offerings/${offering.id}`, { method: "DELETE", credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      offerings = offerings.filter((o) => o.id !== offering.id);
    } catch {
      loadError = "Nie udało się usunąć usługi.";
    }
  }
</script>

<div class="offerings">
  <div class="head">
    <h4>Usługi</h4>
    {#if editingId === null}
      <OwnerOnly>
        <button type="button" class="btn-secondary" onclick={startNew}><i class="fa-solid fa-plus"></i> Dodaj usługę</button>
      </OwnerOnly>
    {/if}
  </div>
  <p class="muted small">Asystent umawia tylko usługi z tej listy - czas trwania wyznacza długość wizyty.</p>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else}
    {#if loadError}<p class="form-error">{loadError}</p>{/if}

    {#if editingId !== null}
      <form class="editor" bind:this={formEl} transition:slide={{ duration: 160 }} onsubmit={(event) => { event.preventDefault(); save(); }}>
        <label class="field">
          <span>Nazwa</span>
          <input type="text" maxlength="120" bind:value={form.name} placeholder="np. Konsultacja" />
        </label>
        <div class="row">
          <label class="field">
            <span>Czas trwania (min)</span>
            <input type="number" min="5" max="480" step="5" bind:value={form.duration_minutes} />
          </label>
          <label class="field">
            <span>Cena (zł)</span>
            <input type="number" min="0" step="0.01" bind:value={form.price} />
          </label>
        </div>
        <label class="field">
          <span>Opis (opcjonalnie)</span>
          <input type="text" maxlength="500" bind:value={form.description} />
        </label>
        {#if resources.length}
          <div class="field">
            <span>Kto wykonuje (brak zaznaczenia = każdy)</span>
            <div class="checks">
              {#each resources as resource (resource.id)}
                <label class="check">
                  <input type="checkbox" checked={form.resource_ids.includes(resource.id)} onchange={() => toggleResource(resource.id)} />
                  {resource.name}
                </label>
              {/each}
            </div>
          </div>
        {/if}
        <label class="check">
          <input type="checkbox" bind:checked={form.is_active} />
          Usługa dostępna dla asystenta
        </label>
        {#if formError}<p class="form-error">{formError}</p>{/if}
        <div class="actions">
          <button type="submit" class="btn-primary" disabled={saving}>{saving ? "Zapisywanie..." : "Zapisz"}</button>
          <button type="button" class="btn-secondary" onclick={() => (editingId = null)} disabled={saving}>Anuluj</button>
        </div>
      </form>
    {/if}

    {#if offerings.length === 0 && editingId === null}
      <p class="muted">Brak usług.</p>
    {:else}
      <ul class="list">
        {#each offerings as offering (offering.id)}
          <li class:inactive={!offering.is_active}>
            <div>
              <strong>{offering.name}</strong>
              <span class="muted small">
                {offering.duration_minutes} min · {offering.price} zł · {performers(offering)}{offering.is_active ? "" : " · nieaktywna"}
              </span>
            </div>
            <div class="item-actions">
              <OwnerOnly>
                <button type="button" class="icon-btn" onclick={() => startEdit(offering)} aria-label={`Edytuj: ${offering.name}`}>
                  <i class="fa-solid fa-pen"></i>
                </button>
                <button type="button" class="icon-btn" onclick={() => remove(offering)} aria-label={`Usuń: ${offering.name}`}>
                  <i class="fa-solid fa-trash"></i>
                </button>
              </OwnerOnly>
            </div>
          </li>
        {/each}
      </ul>
    {/if}
  {/if}
</div>

<style>
  .offerings {
    margin-top: 18px;
    padding-top: 16px;
    border-top: 1px solid var(--border-soft);
  }

  .head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .head h4 {
    font-size: 15px;
    font-weight: 700;
  }

  .muted {
    color: var(--text-500);
  }

  .small {
    font-size: 13px;
  }

  .editor {
    display: flex;
    flex-direction: column;
    gap: 12px;
    margin: 12px 0;
    padding: 14px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
  }

  .row {
    display: flex;
    gap: 12px;
  }

  .field {
    display: flex;
    flex-direction: column;
    gap: 5px;
    flex: 1;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
  }

  .field input {
    padding: 8px 10px;
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
    font-weight: 400;
  }

  .checks {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 16px;
  }

  .check {
    display: flex;
    align-items: center;
    gap: 6px;
    font-size: 14px;
    font-weight: 400;
    cursor: pointer;
  }

  .check input {
    accent-color: var(--pink);
  }

  .list {
    list-style: none;
    padding: 0;
    margin: 10px 0 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .list li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 12px;
    border: 1px solid var(--border);
    border-radius: 8px;
  }

  .list li > div:first-child {
    display: flex;
    flex-direction: column;
    gap: 2px;
    min-width: 0;
  }

  .list li.inactive strong {
    color: var(--text-500);
  }

  .item-actions {
    display: flex;
    gap: 4px;
  }

  .icon-btn {
    background: none;
    border: none;
    color: var(--text-500);
    padding: 6px;
    cursor: pointer;
  }

  .icon-btn:hover {
    color: var(--pink);
  }

  .actions {
    display: flex;
    gap: 10px;
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    border-radius: 6px;
    padding: 9px 20px;
    font-size: 14px;
    font-family: inherit;
    cursor: pointer;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-secondary {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 7px 12px;
    font-size: 13px;
    font-family: inherit;
    cursor: pointer;
  }

  .btn-secondary:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 8px 12px;
    border-radius: 8px;
    font-size: 13px;
  }

  @media (max-width: 640px) {
    .row {
      flex-direction: column;
    }
  }
</style>
