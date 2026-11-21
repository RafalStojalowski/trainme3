<script>
  import { onDestroy, onMount } from "svelte";
  import L from "leaflet";
  import "leaflet/dist/leaflet.css";

  // Wybór położenia lokalu na mapie - ta sama logika co na stronie lokali (LocationsPage):
  // kliknięcie w mapę stawia pinezkę, pinezkę można przeciągnąć, a zmiana współrzędnych z zewnątrz
  // (np. wybór podpowiedzi adresu) przesuwa pinezkę i przybliża mapę.
  let { lat = $bindable(), lng = $bindable(), height = "320px" } = $props();

  const DEFAULT_ZOOM = 15;
  const FOCUS_ZOOM = 16;

  const pinIcon = L.divIcon({
    className: "location-pin",
    html: '<div class="pin-body"><i class="fa-solid fa-building"></i></div>',
    iconSize: [32, 32],
    iconAnchor: [16, 32],
  });

  let container;
  let map;
  let marker;
  // Ostatnie współrzędne ustawione z poziomu mapy - ich zmiana nie powinna ponownie przesuwać widoku.
  let lastFromMap = null;

  function round(value) {
    return Number(value.toFixed(6));
  }

  function setFromMap(latlng) {
    lat = round(latlng.lat);
    lng = round(latlng.lng);
    lastFromMap = `${lat},${lng}`;
  }

  onMount(() => {
    map = L.map(container, { center: [lat, lng], zoom: DEFAULT_ZOOM });
    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    }).addTo(map);

    marker = L.marker([lat, lng], { icon: pinIcon, draggable: true }).addTo(map);
    marker.on("dragend", () => setFromMap(marker.getLatLng()));
    map.on("click", (event) => {
      marker.setLatLng(event.latlng);
      setFromMap(event.latlng);
    });

    // Kontener może mieć jeszcze niepełny rozmiar tuż po pierwszym renderze.
    setTimeout(() => map?.invalidateSize(), 100);
  });

  // Współrzędne zmienione spoza mapy (podpowiedź adresu, pola liczbowe) - pinezka i widok idą za nimi.
  $effect(() => {
    const currentLat = lat;
    const currentLng = lng;
    if (!map || !marker || !Number.isFinite(currentLat) || !Number.isFinite(currentLng)) return;
    if (lastFromMap === `${currentLat},${currentLng}`) return;
    marker.setLatLng([currentLat, currentLng]);
    map.flyTo([currentLat, currentLng], FOCUS_ZOOM, { duration: 0.8 });
  });

  onDestroy(() => {
    map?.remove();
  });
</script>

<div class="map-picker" style={`height:${height}`} bind:this={container}></div>
<p class="map-hint"><i class="fa-solid fa-map-pin"></i> Kliknij na mapie lub przeciągnij znacznik, aby wskazać położenie lokalu.</p>

<style>
  .map-picker {
    width: 100%;
    border-radius: 10px;
    border: 1px solid var(--border);
    overflow: hidden;
    cursor: crosshair;
    z-index: 0;
  }

  .map-hint {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-500);
  }

  .map-hint i {
    color: var(--pink);
    margin-right: 4px;
  }

  /* Pinezka - ten sam wygląd co na stronie lokali. */
  :global(.location-pin) {
    background: transparent;
    border: none;
  }

  :global(.pin-body) {
    width: 32px;
    height: 32px;
    background: var(--pink);
    border: 3px solid white;
    border-radius: 50% 50% 50% 0;
    transform: rotate(-45deg);
    box-shadow: 0 2px 6px rgba(0, 0, 0, 0.3);
    display: flex;
    align-items: center;
    justify-content: center;
  }

  :global(.pin-body i) {
    transform: rotate(45deg);
    color: white;
    font-size: 13px;
  }
</style>
