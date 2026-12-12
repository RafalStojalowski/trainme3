<script>
  import { API_BASE } from "./api.js";
  import { hoursLine } from "./hours.js";
  import SpecialistEditor from "./SpecialistEditor.svelte";
  import { loadOfferingsByLocation } from "./venue.js";

  // Specjaliści gabinetów: gdzie i kiedy przyjmują oraz jakie usługi wykonują.
  let { onOpenLocation } = $props();

  let loading = $state(true);
  let loadError = $state("");
  let locations = $state([]);
  let specialists = $state([]);
  let offerings = $state({}); // { [location_id]: [usługa, ...] }
  let editing = $state(null); // null | "new" | id specjalisty

  async function getJson(path) {
    const res = await fetch(`${API_BASE}${path}`, { credentials: "include" });
    if (!res.ok) throw new Error(String(res.status));
    return res.json();
  }

  async function load() {
    try {
      const [locationList, specialistList] = await Promise.all([getJson("/api/locations"), getJson("/api/specialists")]);
      offerings = await loadOfferingsByLocation(specialistList.flatMap((s) => s.placements));
      locations = locationList;
      specialists = specialistList;
      loadError = "";
    } catch {
      loadError = "Nie udało się wczytać specjalistów. Spróbuj odświeżyć stronę.";
    } finally {
      loading = false;
    }
  }

  load();

  // Usługa bez przypisanych osób jest wykonywana przez wszystkich z lokalizacji.
  function servicesOf(placement) {
    return (offerings[placement.location_id] ?? [])
      .filter((o) => o.is_active && (!o.resource_ids.length || o.resource_ids.includes(placement.resource_id)))
      .map((o) => o.name);
  }

  function saved() {
    editing = null;
    load();
  }
</script>

<section class="card">
  <div class="head">
    <h2>Specjaliści</h2>
    {#if locations.length && editing === null}
      <button type="button" class="btn" onclick={() => (editing = "new")}><i class="fa-solid fa-plus"></i> Dodaj specjalistę</button>
    {/if}
  </div>
  <p class="muted">
    Jedna osoba może przyjmować w kilku lokalizacjach, ale nie w tym samym czasie. Usługi przypiszesz na stronie lokalizacji.
  </p>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if loadError}
    <p class="error" role="alert">{loadError}</p>
  {:else if !locations.length}
    <p class="muted">Najpierw dodaj lokalizację na stronie Lokalizacje.</p>
  {:else}
    {#if editing === "new"}
      <div class="form"><SpecialistEditor {locations} onSaved={saved} onCancel={() => (editing = null)} /></div>
    {/if}
    {#if specialists.length}
      <ul>
        {#each specialists as specialist (specialist.id)}
          <li>
            {#if editing === specialist.id}
              <SpecialistEditor {specialist} {locations} onSaved={saved} onCancel={() => (editing = null)} />
            {:else}
              <div class="head">
                <div>
                  <strong>{specialist.name}</strong>
                  {#if specialist.description}<span class="line">{specialist.description}</span>{/if}
                </div>
                {#if editing === null}
                  <button type="button" class="btn" onclick={() => (editing = specialist.id)} aria-label={`Edytuj: ${specialist.name}`}>
                    Edytuj
                  </button>
                {/if}
              </div>
              {#each specialist.placements as placement (placement.resource_id)}
                <div class="place">
                  <button type="button" class="link" onclick={() => onOpenLocation(placement.location_id)}>
                    <i class="fa-solid fa-location-dot" aria-hidden="true"></i> {placement.location_name}
                  </button>
                  {#if placement.is_active}
                    <span class="line">
                      {placement.working_hours ? hoursLine(placement.working_hours) : "Godziny jak w lokalizacji"}
                    </span>
                    <span class="line">
                      {servicesOf(placement).length
                        ? `Usługi: ${servicesOf(placement).join(", ")}`
                        : "Brak przypisanej usługi - asystent nie umówi tu wizyty do tej osoby."}
                    </span>
                  {:else}
                    <span class="line">Wyłączony w tej lokalizacji</span>
                  {/if}
                </div>
              {/each}
            {/if}
          </li>
        {/each}
      </ul>
    {:else if editing === null}
      <p class="muted">Brak specjalistów.</p>
    {/if}
  {/if}
</section>

<style>
  .card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
    margin-bottom: 16px;
  }

  h2 {
    font-size: 17px;
    font-weight: 700;
    margin-bottom: 6px;
  }

  .muted,
  .line {
    font-size: 13px;
    color: var(--text-500);
  }

  .head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
  }

  .btn {
    flex-shrink: 0;
    background: var(--surface);
    border: 1px solid var(--border-gray);
    border-radius: 6px;
    padding: 7px 14px;
    color: var(--text-800);
    font-family: inherit;
    font-size: 13px;
    cursor: pointer;
  }

  .form {
    margin-top: 16px;
  }

  .place {
    margin-top: 10px;
  }

  .link {
    background: none;
    border: none;
    padding: 0;
    color: var(--pink-text);
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    text-decoration: underline;
    cursor: pointer;
  }

  ul {
    list-style: none;
    margin: 16px 0 0;
    padding: 0;
    border: 1px solid var(--border);
    border-radius: 8px;
  }

  li {
    padding: 11px 14px;
    font-size: 14px;
    overflow-wrap: anywhere;
  }

  li + li {
    border-top: 1px solid var(--border);
  }

  .line {
    display: block;
    margin-top: 2px;
  }

  .error {
    font-size: 14px;
    color: var(--pink-text);
  }

  @media (max-width: 640px) {
    .card {
      padding: 16px;
    }
  }
</style>
