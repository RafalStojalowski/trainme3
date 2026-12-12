<script>
  import { API_BASE } from "./api.js";
  import { hoursLine } from "./hours.js";
  import { loadOfferingsByLocation } from "./venue.js";

  // Przypisania lekarza do lokalizacji: godziny pracy i usługi w każdej z nich.
  let { placements, onOpenLocation = null } = $props();

  let offerings = $state(null); // { [location_id]: [usługa, ...] }, null = jeszcze nie wczytane
  let locationHours = $state({}); // { [location_id]: godziny przyjęć lokalizacji }

  // Lekarz bez własnych godzin pracuje wtedy, gdy otwarta jest lokalizacja - pokazujemy te godziny wprost.
  async function loadLocationHours(ids) {
    const entries = await Promise.all(
      ids.map(async (id) => {
        const res = await fetch(`${API_BASE}/api/locations/${id}/details`, { credentials: "include" });
        if (!res.ok) throw new Error(String(res.status));
        const data = await res.json();
        return [id, data.details.opening_hours ?? data.default_opening_hours];
      }),
    );
    return Object.fromEntries(entries);
  }

  $effect(() => {
    const active = placements.filter((placement) => placement.is_active);
    let stale = false;
    loadOfferingsByLocation(active)
      .then((result) => !stale && (offerings = result))
      .catch(() => {
        // Bez listy usług i tak pokazujemy lokalizacje i godziny.
      });
    loadLocationHours(active.filter((placement) => !placement.working_hours).map((placement) => placement.location_id))
      .then((result) => !stale && (locationHours = result))
      .catch(() => {
        // Zostaje sam opis „godziny jak w lokalizacji”.
      });
    return () => (stale = true);
  });

  function hoursText(placement) {
    if (placement.working_hours) return hoursLine(placement.working_hours);
    const hours = locationHours[placement.location_id];
    if (!hours) return "Godziny jak w lokalizacji";
    if (!Object.values(hours).some((ranges) => ranges?.length)) return "Brak godzin pracy - lokalizacja nie ma ustawionych godzin przyjęć.";
    return `${hoursLine(hours)} (jak w lokalizacji)`;
  }

  // Usługa bez przypisanych osób jest wykonywana przez wszystkich z lokalizacji.
  function servicesText(placement) {
    const names = (offerings[placement.location_id] ?? [])
      .filter((o) => o.is_active && (!o.resource_ids.length || o.resource_ids.includes(placement.resource_id)))
      .map((o) => o.name);
    return names.length
      ? `Usługi: ${names.join(", ")}`
      : "Brak przypisanej usługi - asystent nie umówi tu wizyty do tej osoby.";
  }
</script>

{#each placements as placement (placement.resource_id)}
  <div class="place">
    {#if onOpenLocation}
      <button type="button" class="link" onclick={() => onOpenLocation(placement.location_id)}>
        <i class="fa-solid fa-location-dot" aria-hidden="true"></i> {placement.location_name}
      </button>
    {:else}
      <strong class="name"><i class="fa-solid fa-location-dot" aria-hidden="true"></i> {placement.location_name}</strong>
    {/if}
    {#if placement.is_active}
      <span class="line">{hoursText(placement)}</span>
      {#if offerings}<span class="line">{servicesText(placement)}</span>{/if}
    {:else}
      <span class="line">Wyłączony w tej lokalizacji</span>
    {/if}
  </div>
{/each}

<style>
  .place {
    margin-top: 10px;
  }

  .name {
    font-size: 13px;
  }

  .link {
    background: none;
    border: none;
    padding: 0;
    color: var(--pink-text);
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    text-align: left;
    text-decoration: underline;
    cursor: pointer;
  }

  .line {
    display: block;
    margin-top: 2px;
    font-size: 13px;
    color: var(--text-500);
  }
</style>
