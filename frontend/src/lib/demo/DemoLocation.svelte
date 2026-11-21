<script>
  import { API_BASE } from "../api.js";
  import AddressAutocomplete from "../AddressAutocomplete.svelte";
  import LocationMapPicker from "../LocationMapPicker.svelte";

  // Lokal wersji pokazowej - rezerwuje się go w całości (bez pokoi), więc liczba gości i cena są przy lokalu.
  let location = $state(null);
  let loading = $state(true);
  let error = $state("");

  let info = $state(null);
  let saving = $state(false);
  let saved = $state(false);

  async function load() {
    try {
      const res = await fetch(`${API_BASE}/api/demo/location`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      location = await res.json();
      info = {
        name: location.name,
        address: location.address,
        description: location.description,
        latitude: location.latitude,
        longitude: location.longitude,
        capacity: location.capacity,
        price: location.price,
      };
    } catch {
      error = "Nie udało się wczytać lokalu.";
    } finally {
      loading = false;
    }
  }

  load();

  function validate() {
    if (!info.name.trim()) return "Podaj nazwę lokalu.";
    const capacity = Number(info.capacity);
    if (!Number.isInteger(capacity) || capacity < 1 || capacity > 50) return "Liczba gości musi wynosić od 1 do 50.";
    const price = Number(info.price);
    if (!Number.isFinite(price) || price < 0 || price > 1000000) return "Podaj poprawną cenę za noc.";
    return "";
  }

  async function save(event) {
    event.preventDefault();
    saved = false;
    error = validate();
    if (error) return;
    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/demo/location`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...info, capacity: Number(info.capacity), price: Number(info.price) }),
      });
      if (!res.ok) {
        error = "Nie udało się zapisać danych lokalu.";
        return;
      }
      location = await res.json();
      saved = true;
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }
</script>

<h1 class="page-title">Lokal</h1>
<p class="muted">Dane lokalu, który asystent proponuje gościom. Rezerwuje się go w całości.</p>

{#if loading}
  <p class="muted">Ładowanie...</p>
{:else if !location}
  <div class="form-error">{error}</div>
{:else}
  <form class="card" onsubmit={save}>
    <h2>Dane lokalu</h2>
    <div class="row">
      <label class="field">
        <span>Nazwa</span>
        <input type="text" maxlength="255" bind:value={info.name} />
      </label>
      <div class="field">
        <label for="demo-location-address">Adres</label>
        <!-- Wybór podpowiedzi ustawia współrzędne, a mapa przybliża się do adresu (jak na stronie lokali). -->
        <AddressAutocomplete
          id="demo-location-address"
          bind:value={info.address}
          placeholder="Zacznij wpisywać adres"
          onSelect={(result) => {
            info.latitude = result.lat;
            info.longitude = result.lng;
          }}
        />
      </div>
    </div>
    <div class="field">
      <span>Położenie na mapie</span>
      <LocationMapPicker bind:lat={info.latitude} bind:lng={info.longitude} />
    </div>
    <div class="row">
      <label class="field">
        <span>Maks. liczba gości</span>
        <input type="number" min="1" max="50" step="1" bind:value={info.capacity} />
      </label>
      <label class="field">
        <span>Cena za noc (zł)</span>
        <input type="number" min="0" step="0.01" bind:value={info.price} />
      </label>
    </div>
    <label class="field">
      <span>Opis <span class="optional">(opcjonalnie)</span></span>
      <input type="text" maxlength="500" bind:value={info.description} placeholder="np. kameralny apartament w centrum miasta" />
    </label>
    {#if error}<div class="form-error">{error}</div>{/if}
    <div class="actions">
      <button type="submit" class="btn-primary" disabled={saving}>{saving ? "Zapisywanie..." : "Zapisz"}</button>
      {#if saved}<span class="saved"><i class="fa-solid fa-circle-check"></i> Zapisano.</span>{/if}
    </div>
  </form>
{/if}

<style>
  .optional {
    font-weight: 400;
    color: var(--text-500);
  }
</style>
