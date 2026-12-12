<script>
  import LocationDetailsCard from "./LocationDetailsCard.svelte";
  import { DEFAULT_VENUE, bookingWhen, capitalize } from "./venue.js";
  import { onMount, onDestroy, tick } from "svelte";
  import { fade, fly, slide } from "svelte/transition";
  import { cubicInOut } from "svelte/easing";
  import L from "leaflet";
  import "leaflet/dist/leaflet.css";
  import { API_BASE } from "./api.js";
  import OwnerOnly from "./OwnerOnly.svelte";
  import { capitalizeName } from "./format.js";
  import { hoursLine } from "./hours.js";
  import SpecialistEditor from "./SpecialistEditor.svelte";
  import AddressAutocomplete from "./AddressAutocomplete.svelte";

  const LAYOUT_TRANSITION_MS = 500;

  let { onBack, cleaningEnabled = true, onOpenBusinessInfo, onAddDoctor, venue = DEFAULT_VENUE, initialLocationId = null } = $props();

  // Słownictwo i pola zasobów zależne od typu lokali konta.
  const NAME_PLACEHOLDERS = {
    accommodation: "np. Pokój Deluxe",
    restaurant: "np. Stolik 4 przy oknie",
    service_point: "np. Stanowisko 1 – Anna",
    clinic: "np. dr Anna Nowak",
  };
  const ADD_LABELS = {
    accommodation: "Dodaj pokój",
    restaurant: "Dodaj stolik",
    service_point: "Dodaj stanowisko",
    clinic: "Dodaj lekarza",
  };
  let isAccommodation = $derived(venue.type === "accommodation");
  // Noclegi bez pokoi (konfigurator): lokal ma jeden zasób „Cały lokal” - edytujemy tylko jego pojemność i cenę.
  // Gabinety: specjalista może przyjmować w kilku lokalizacjach, więc ma własny formularz z godzinami pracy.
  let isClinic = $derived(venue.type === "clinic");
  let specialists = $state([]);
  let specialistsError = $state("");
  let specialistById = $derived(Object.fromEntries(specialists.map((s) => [s.id, s])));

  async function loadSpecialists() {
    if (!isClinic) return;
    try {
      const res = await fetch(`${API_BASE}/api/specialists`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      specialists = await res.json();
      specialistsError = "";
    } catch {
      specialistsError = "Nie udało się wczytać godzin pracy lekarzy. Odśwież stronę.";
    }
  }

  function specialistHours(room) {
    const placement = specialistById[room.specialist_id]?.placements.find((p) => p.resource_id === room.id);
    if (!placement) return "";
    return placement.working_hours ? `Przyjmuje: ${hoursLine(placement.working_hours)}` : "Godziny jak w lokalizacji";
  }

  function otherPlaces(room) {
    const others = specialistById[room.specialist_id]?.placements.filter((p) => p.resource_id !== room.id) ?? [];
    return others.map((p) => p.location_name).join(", ");
  }

  async function refreshDetail() {
    const res = await fetch(`${API_BASE}/api/locations/${detailLocation.id}`, { credentials: "include" });
    if (!res.ok) throw new Error(String(res.status));
    detailLocation = await res.json();
  }

  async function specialistSaved() {
    editingRoomId = null;
    try {
      await refreshDetail();
    } catch {
      specialistsError = "Zmiany zapisano, ale nie udało się odświeżyć listy. Odśwież stronę.";
      return;
    }
    await loadSpecialists();
  }

  let roomActionError = $state("");

  let wholeMode = $derived(venue.use_rooms === false);
  let capacityLabel = $derived(
    wholeMode ? "Maks. liczba gości" : venue.type === "restaurant" ? "Liczba miejsc" : "Ilość osób",
  );
  let descriptionLabel = $derived(isAccommodation ? "Udogodnienia" : venue.type === "clinic" ? "Specjalizacja / opis" : "Opis");
  let descriptionPlaceholder = $derived(
    isAccommodation ? "np. Wi-Fi, TV, balkon" : venue.type === "restaurant" ? "np. przy oknie, ogródek" : "",
  );

  function resourceSummary(room) {
    const parts = [];
    if (venue.uses_party_size) parts.push(`${room.capacity} os.`);
    if (venue.resource_has_price) parts.push(`${formatPrice(room.price)} zł / noc`);
    return parts.join(" · ");
  }

  const POLAND_CENTER = [52.05, 19.48];
  const POLAND_ZOOM = 6;

  let mapContainer;
  let map;
  let markers = [];
  let locationPickerMarker;
  let pickerActive = false;

  let locations = $state([]);
  let loading = $state(true);
  let searchQuery = $state("");

  let detailLocation = $state(null);
  let detailLoading = $state(false);

  let showAddRoomForm = $state(false);
  let newRoomName = $state("");
  let newRoomCapacity = $state(2);
  let newRoomPrice = $state(200);

  function formatPrice(value) {
    return Number(value).toLocaleString("pl-PL", { minimumFractionDigits: 0, maximumFractionDigits: 2 });
  }
  let newRoomAmenities = $state("");
  let addingRoom = $state(false);
  let addRoomError = $state("");

  let editingRoomId = $state(null);
  let editRoomName = $state("");
  let editRoomCapacity = $state(2);
  let editRoomPrice = $state(200);
  let editRoomAmenities = $state("");
  let savingRoom = $state(false);
  let editRoomError = $state("");

  let confirmDeleteRoomId = $state(null);
  let deletingRoom = $state(false);

  let showAddLocationPanel = $state(false);
  let newLocationName = $state("");
  let newLocationAddress = $state("");
  let newLocationDescription = $state("");
  let newLocationLat = $state(52.2297);
  let newLocationLng = $state(21.0122);
  let addingLocation = $state(false);
  let addLocationError = $state("");

  let editingLocationId = $state(null);
  let editLocationName = $state("");
  let editLocationAddress = $state("");
  let editLocationDescription = $state("");
  let editLocationLat = $state(52.2297);
  let editLocationLng = $state(21.0122);
  let savingLocationDetails = $state(false);
  let editLocationError = $state("");

  let filteredLocations = $derived(
    locations.filter((location) => {
      const query = searchQuery.trim().toLowerCase();
      if (!query) return true;
      return (
        location.name.toLowerCase().includes(query) ||
        location.address.toLowerCase().includes(query)
      );
    }),
  );

  let currentReservations = $derived(
    detailLocation?.resources.filter((room) => room.current_booking) ?? [],
  );

  const pinIcon = L.divIcon({
    className: "location-pin",
    html: '<div class="pin-body"><i class="fa-solid fa-building"></i></div>',
    iconSize: [32, 32],
    iconAnchor: [16, 32],
    popupAnchor: [0, -30],
  });

  let selectedLocationId = $state(null);

  // Kafelek zaznaczony na liście (kliknięciem albo przez znacznik na mapie) jest podświetlony i przewinięty do widoku.
  async function selectLocation(location, { scroll = false } = {}) {
    selectedLocationId = location.id;
    if (!scroll) return;

    // Filtr wyszukiwania mógł ukryć ten kafelek - wtedy go czyścimy, żeby zaznaczenie było widoczne.
    if (!filteredLocations.some((item) => item.id === location.id)) searchQuery = "";
    await tick();
    document
      .getElementById(`location-item-${location.id}`)
      ?.scrollIntoView({ block: "nearest", behavior: "smooth" });
  }

  function renderMarkers() {
    markers.forEach((marker) => marker.remove());
    markers = locations.map((location) =>
      L.marker([location.latitude, location.longitude], { icon: pinIcon })
        .addTo(map)
        .bindPopup(`<strong>${location.name}</strong><br>${location.address}`)
        .on("click", () => selectLocation(location, { scroll: true })),
    );
  }

  async function loadLocations() {
    loading = true;
    try {
      const res = await fetch(`${API_BASE}/api/locations`, { credentials: "include" });
      if (res.ok) {
        locations = await res.json();
        renderMarkers();
      }
    } finally {
      loading = false;
    }
  }

  function focusLocation(location) {
    selectLocation(location);
    map?.flyTo([location.latitude, location.longitude], 14, { duration: 0.8 });
  }

  function handleMapPick(e) {
    const lat = Number(e.latlng.lat.toFixed(6));
    const lng = Number(e.latlng.lng.toFixed(6));
    if (editingLocationId !== null) {
      editLocationLat = lat;
      editLocationLng = lng;
    } else {
      newLocationLat = lat;
      newLocationLng = lng;
    }
  }

  // Wybór podpowiedzi adresu: współrzędne trafiają do formularza, a mapa przybliża się do tego miejsca.
  // Pinezkę można potem jeszcze ręcznie przesunąć.
  function applyGeocodedAddress(result) {
    if (editingLocationId !== null) {
      editLocationLat = result.lat;
      editLocationLng = result.lng;
    } else {
      newLocationLat = result.lat;
      newLocationLng = result.lng;
    }
    map?.flyTo([result.lat, result.lng], 16, { duration: 0.8 });
  }

  function syncPickerMarker(lat, lng) {
    if (!map || !Number.isFinite(lat) || !Number.isFinite(lng)) return;

    if (!locationPickerMarker) {
      locationPickerMarker = L.marker([lat, lng], { icon: pinIcon, draggable: true }).addTo(map);
      locationPickerMarker.on("dragend", () => {
        const pos = locationPickerMarker.getLatLng();
        const roundedLat = Number(pos.lat.toFixed(6));
        const roundedLng = Number(pos.lng.toFixed(6));
        if (editingLocationId !== null) {
          editLocationLat = roundedLat;
          editLocationLng = roundedLng;
        } else {
          newLocationLat = roundedLat;
          newLocationLng = roundedLng;
        }
      });
    } else {
      locationPickerMarker.setLatLng([lat, lng]);
    }
  }

  function enableLocationPicker(lat, lng) {
    if (!map || pickerActive) return;
    pickerActive = true;
    markers.forEach((marker) => marker.remove());
    map.on("click", handleMapPick);
    syncPickerMarker(lat, lng);
  }

  function disableLocationPicker() {
    if (!map || !pickerActive) return;
    pickerActive = false;
    map.off("click", handleMapPick);
    locationPickerMarker?.remove();
    locationPickerMarker = null;
    renderMarkers();
  }

  $effect(() => {
    const adding = showAddLocationPanel;
    const editing = editingLocationId !== null;
    if (!map) return;
    if (adding) {
      enableLocationPicker(newLocationLat, newLocationLng);
    } else if (editing) {
      enableLocationPicker(editLocationLat, editLocationLng);
    } else {
      disableLocationPicker();
    }
  });

  $effect(() => {
    const lat = showAddLocationPanel ? newLocationLat : editLocationLat;
    const lng = showAddLocationPanel ? newLocationLng : editLocationLng;
    if (!pickerActive) return;
    syncPickerMarker(lat, lng);
  });

  function formatDate(isoDate) {
    const [year, month, day] = isoDate.split("-");
    return `${day}.${month}.${year}`;
  }

  function resetAddRoomForm() {
    showAddRoomForm = false;
    newRoomName = "";
    newRoomCapacity = 2;
    newRoomPrice = 200;
    newRoomAmenities = "";
    addRoomError = "";
    confirmDeleteRoomId = null;
  }

  function cancelEditRoom() {
    editingRoomId = null;
    editRoomError = "";
  }

  function startEditRoom(room) {
    resetAddRoomForm();
    editingRoomId = room.id;
    editRoomName = room.name;
    editRoomCapacity = room.capacity;
    editRoomPrice = room.price;
    editRoomAmenities = room.description;
    editRoomError = "";
    cleaningStateError = "";
  }

  async function saveEditRoom() {
    if (editingRoomId === null) return;
    if (!editRoomName.trim()) {
      editRoomError = "Podaj nazwę pokoju.";
      return;
    }

    savingRoom = true;
    editRoomError = "";
    try {
      const res = await fetch(`${API_BASE}/api/resources/${editingRoomId}`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: editRoomName.trim(),
          capacity: venue.uses_party_size ? Number(editRoomCapacity) : 1,
          price: venue.resource_has_price ? Number(editRoomPrice) : 0,
          description: editRoomAmenities.trim(),
        }),
      });
      if (res.ok) {
        const updatedRoom = await res.json();
        detailLocation = {
          ...detailLocation,
          resources: detailLocation.resources.map((room) => (room.id === updatedRoom.id ? updatedRoom : room)),
        };
        cancelEditRoom();
      } else {
        editRoomError = "Nie udało się zapisać zmian. Spróbuj ponownie.";
      }
    } finally {
      savingRoom = false;
    }
  }

  function cancelEditLocationDetails() {
    editingLocationId = null;
    editLocationError = "";
  }

  function startEditLocationDetails(location) {
    showAddLocationPanel = false;
    editingLocationId = location.id;
    editLocationName = location.name;
    editLocationAddress = location.address;
    editLocationDescription = location.description;
    editLocationLat = location.latitude;
    editLocationLng = location.longitude;
    editLocationError = "";
  }

  async function saveEditLocationDetails() {
    if (editingLocationId === null) return;
    if (!editLocationName.trim()) {
      editLocationError = "Podaj nazwę lokalizacji.";
      return;
    }

    savingLocationDetails = true;
    editLocationError = "";
    try {
      const res = await fetch(`${API_BASE}/api/locations/${editingLocationId}`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: editLocationName.trim(),
          address: editLocationAddress.trim(),
          description: editLocationDescription.trim(),
          latitude: Number(editLocationLat),
          longitude: Number(editLocationLng),
        }),
      });
      if (res.ok) {
        const updated = await res.json();
        locations = locations.map((location) => (location.id === updated.id ? updated : location));
        renderMarkers();
        cancelEditLocationDetails();
      } else {
        editLocationError = "Nie udało się zapisać zmian. Spróbuj ponownie.";
      }
    } finally {
      savingLocationDetails = false;
    }
  }

  async function openDetail(location) {
    detailLoading = true;
    resetAddRoomForm();
    cancelEditRoom();
    cancelEditLocationDetails();
    resetAddLocationForm();
    try {
      const res = await fetch(`${API_BASE}/api/locations/${location.id}`, { credentials: "include" });
      if (res.ok) {
        detailLocation = await res.json();
        roomActionError = "";
        loadSpecialists();
        // Poczekaj aż animacja przesunięcia/zmiany rozmiaru mapy się zakończy,
        // zanim przeliczymy jej wymiary i dolecimy do budynku.
        setTimeout(() => {
          map?.invalidateSize();
          map?.flyTo([detailLocation.latitude, detailLocation.longitude], 15, { duration: 0.8 });
        }, LAYOUT_TRANSITION_MS);
      }
    } finally {
      detailLoading = false;
    }
  }

  function closeDetail() {
    detailLocation = null;
    resetAddRoomForm();
    cancelEditRoom();
    cancelEditLocationDetails();
    setTimeout(() => {
      map?.invalidateSize();
      map?.flyTo(POLAND_CENTER, POLAND_ZOOM, { duration: 0.8 });
    }, LAYOUT_TRANSITION_MS);
  }

  function toggleAddRoomForm() {
    cancelEditRoom();
    showAddRoomForm = !showAddRoomForm;
    addRoomError = "";
  }

  async function submitNewRoom() {
    if (!detailLocation) return;
    if (!newRoomName.trim()) {
      addRoomError = "Podaj nazwę.";
      return;
    }

    addingRoom = true;
    addRoomError = "";
    try {
      const res = await fetch(`${API_BASE}/api/locations/${detailLocation.id}/resources`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newRoomName.trim(),
          capacity: venue.uses_party_size ? Number(newRoomCapacity) : 1,
          price: venue.resource_has_price ? Number(newRoomPrice) : 0,
          description: newRoomAmenities.trim(),
        }),
      });
      if (res.ok) {
        const room = await res.json();
        detailLocation = { ...detailLocation, resources: [...detailLocation.resources, room] };
        resetAddRoomForm();
      } else {
        addRoomError = `Nie udało się dodać: ${venue.resource_singular}. Spróbuj ponownie.`;
      }
    } catch {
      addRoomError = "Nie udało się połączyć z serwerem.";
    } finally {
      addingRoom = false;
    }
  }

  function toggleAddLocationPanel() {
    cancelEditLocationDetails();
    showAddLocationPanel = !showAddLocationPanel;
    addLocationError = "";
  }

  function resetAddLocationForm() {
    showAddLocationPanel = false;
    newLocationName = "";
    newLocationAddress = "";
    newLocationDescription = "";
    newLocationLat = 52.2297;
    newLocationLng = 21.0122;
    addLocationError = "";
  }

  async function submitNewLocation() {
    if (!newLocationName.trim()) {
      addLocationError = "Podaj nazwę lokalizacji.";
      return;
    }

    addingLocation = true;
    addLocationError = "";
    try {
      const res = await fetch(`${API_BASE}/api/locations`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          name: newLocationName.trim(),
          address: newLocationAddress.trim(),
          description: newLocationDescription.trim(),
          latitude: Number(newLocationLat),
          longitude: Number(newLocationLng),
        }),
      });
      if (res.ok) {
        const location = await res.json();
        locations = [...locations, location];
        resetAddLocationForm();
      } else {
        addLocationError = "Nie udało się dodać lokalizacji. Spróbuj ponownie.";
      }
    } finally {
      addingLocation = false;
    }
  }

  function requestDeleteRoom(roomId) {
    confirmDeleteRoomId = roomId;
  }

  function cancelDeleteRoom() {
    confirmDeleteRoomId = null;
  }

  // Pokój, stolik, stanowisko albo specjalista z rezerwacjami nie jest usuwany, tylko dezaktywowany.
  function keepsBookings(room) {
    return room.booking_count > 0;
  }

  async function deactivateRoom(room) {
    deletingRoom = true;
    try {
      if (room.is_active) await toggleRoomActive(room);
    } finally {
      deletingRoom = false;
      confirmDeleteRoomId = null;
    }
  }

  async function confirmDeleteRoom(roomId) {
    if (!detailLocation) return;
    deletingRoom = true;
    try {
      const res = await fetch(`${API_BASE}/api/resources/${roomId}`, { method: "DELETE", credentials: "include" });
      if (res.ok) {
        detailLocation = { ...detailLocation, resources: detailLocation.resources.filter((room) => room.id !== roomId) };
        roomActionError = "";
        loadSpecialists();
      } else if (res.status === 409) {
        // Rezerwacja doszła po otwarciu strony (np. przyjął ją asystent) - po odświeżeniu pojawia się ostrzeżenie.
        await refreshDetail();
        return;
      } else {
        roomActionError = "Nie udało się usunąć. Spróbuj ponownie.";
      }
      confirmDeleteRoomId = null;
    } catch {
      roomActionError = "Nie udało się połączyć z serwerem.";
      confirmDeleteRoomId = null;
    } finally {
      deletingRoom = false;
    }
  }

  let editingRoom = $derived(detailLocation?.resources.find((room) => room.id === editingRoomId) ?? null);
  let cleaningStateSaving = $state(false);
  let cleaningStateError = $state("");

  // Zmiana stanu sprzątania działa od razu (to osobna akcja, nie część formularza z danymi pokoju).
  async function setCleaningState(needsCleaning) {
    if (!editingRoom || editingRoom.needs_cleaning === needsCleaning) return;
    cleaningStateSaving = true;
    cleaningStateError = "";
    try {
      const res = await fetch(`${API_BASE}/api/resources/${editingRoom.id}/cleaning`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ needs_cleaning: needsCleaning }),
      });
      if (!res.ok) {
        cleaningStateError = "Nie udało się zmienić stanu sprzątania.";
        return;
      }
      const updated = await res.json();
      detailLocation = {
        ...detailLocation,
        resources: detailLocation.resources.map((room) => (room.id === updated.id ? updated : room)),
      };
    } catch {
      cleaningStateError = "Nie udało się połączyć z serwerem.";
    } finally {
      cleaningStateSaving = false;
    }
  }

  let togglingRoomId = $state(null);

  // Nieaktywny pokój zostaje na liście, ale asystenci i serwis sprzątający go nie widzą.
  async function toggleRoomActive(room) {
    if (!detailLocation) return;
    togglingRoomId = room.id;
    try {
      const res = await fetch(`${API_BASE}/api/resources/${room.id}/active`, {
        method: "PATCH",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: !room.is_active }),
      });
      if (res.ok) {
        const updated = await res.json();
        detailLocation = {
          ...detailLocation,
          resources: detailLocation.resources.map((item) => (item.id === updated.id ? updated : item)),
        };
        roomActionError = "";
        loadSpecialists();
      } else {
        // 409: godziny pracy specjalisty kolidują z inną lokalizacją - komunikat z backendu jest po polsku.
        const body = res.status === 409 ? await res.json().catch(() => ({})) : {};
        roomActionError = typeof body.detail === "string" ? body.detail : "Nie udało się zmienić stanu. Spróbuj ponownie.";
      }
    } catch {
      roomActionError = "Nie udało się połączyć z serwerem.";
    } finally {
      togglingRoomId = null;
    }
  }

  onMount(() => {
    map = L.map(mapContainer, {
      center: POLAND_CENTER,
      zoom: POLAND_ZOOM,
    });

    L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
      maxZoom: 19,
    }).addTo(map);

    // Kontener może mieć jeszcze niepełny rozmiar tuż po pierwszym renderze.
    setTimeout(() => map?.invalidateSize(), 100);

    loadLocations().then(() => {
      const initial = locations.find((location) => location.id === initialLocationId);
      if (initial) return openDetail(initial);
    }).catch(() => {});
  });

  onDestroy(() => {
    // Przerywamy trwający przelot, a opóźnione wywołania (setTimeout) trafiają na map = null.
    map?.stop();
    map?.remove();
    map = null;
  });
</script>

<div class="locations-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <div class="page-header-text">
      <h1>Zarządzanie <span class="highlight">lokalizacjami</span></h1>
      <p>Przeglądaj obiekty na mapie i sprawdzaj ich dane.</p>
    </div>
  </div>

  {#if detailLocation}
    <button class="back-to-overview" onclick={closeDetail}>
      <i class="fa-solid fa-arrow-rotate-left"></i> Powrót do widoku ogólnego
    </button>
  {:else}
    <div class="list-actions-row">
      <OwnerOnly>
        <button class="add-location-toggle" onclick={toggleAddLocationPanel}>
          <i class="fa-solid {showAddLocationPanel ? 'fa-xmark' : 'fa-plus'}"></i>
          {showAddLocationPanel ? "Anuluj" : "Dodaj lokalizację"}
        </button>
      </OwnerOnly>
    </div>
  {/if}

  <div class="content-layout" class:detail-mode={!!detailLocation}>
    <div class="map-card">
      <div class="map-container" class:picking={showAddLocationPanel || editingLocationId !== null} bind:this={mapContainer}></div>
    </div>

    {#if !detailLocation}
      {#if showAddLocationPanel}
        <div
          class="add-location-panel"
          in:fly={{ x: -320, duration: 400, easing: cubicInOut }}
          out:fly={{ x: -320, duration: 400, easing: cubicInOut }}
        >
          <h3>Nowa lokalizacja</h3>
          <p class="add-location-hint">
            <i class="fa-solid fa-map-pin"></i> Kliknij na mapie, aby wskazać położenie obiektu.
          </p>
          <div class="add-location-form">
            <div class="form-row">
              <label for="new-location-name">Nazwa</label>
              <input id="new-location-name" type="text" placeholder="np. Apartamenty Centrum" bind:value={newLocationName} />
            </div>
            <div class="form-row">
              <label for="new-location-address">Adres</label>
              <AddressAutocomplete
                id="new-location-address"
                placeholder="Zacznij pisać, np. Kwiatowa 5 Warszawa"
                bind:value={newLocationAddress}
                onSelect={applyGeocodedAddress}
              />
            </div>
            <div class="form-row">
              <label for="new-location-description">Opis</label>
              <input id="new-location-description" type="text" placeholder="Krótki opis obiektu" bind:value={newLocationDescription} />
            </div>
            <div class="form-row form-row-split">
              <div>
                <label for="new-location-lat">Szerokość geogr.</label>
                <input id="new-location-lat" type="number" step="0.0001" min="-90" max="90" bind:value={newLocationLat} />
              </div>
              <div>
                <label for="new-location-lng">Długość geogr.</label>
                <input id="new-location-lng" type="number" step="0.0001" min="-180" max="180" bind:value={newLocationLng} />
              </div>
            </div>
            {#if addLocationError}
              <p class="add-room-error">{addLocationError}</p>
            {/if}
            <button class="add-room-submit" onclick={submitNewLocation} disabled={addingLocation}>
              {addingLocation ? "Dodawanie..." : "Dodaj lokalizację"}
            </button>
          </div>
        </div>
      {:else if editingLocationId !== null}
        <div
          class="add-location-panel"
          in:fly={{ x: -320, duration: 400, easing: cubicInOut }}
          out:fly={{ x: -320, duration: 400, easing: cubicInOut }}
        >
          <h3>Edytuj lokalizację</h3>
          <p class="add-location-hint">
            <i class="fa-solid fa-map-pin"></i> Kliknij na mapie lub przeciągnij znacznik, aby zmienić położenie obiektu.
          </p>
          <div class="add-location-form">
            <div class="form-row">
              <label for="edit-location-name">Nazwa</label>
              <input id="edit-location-name" type="text" bind:value={editLocationName} />
            </div>
            <div class="form-row">
              <label for="edit-location-address">Adres</label>
              <AddressAutocomplete
                id="edit-location-address"
                bind:value={editLocationAddress}
                onSelect={applyGeocodedAddress}
              />
            </div>
            <div class="form-row">
              <label for="edit-location-description">Opis</label>
              <input id="edit-location-description" type="text" bind:value={editLocationDescription} />
            </div>
            <div class="form-row form-row-split">
              <div>
                <label for="edit-location-lat">Szerokość geogr.</label>
                <input id="edit-location-lat" type="number" step="0.0001" min="-90" max="90" bind:value={editLocationLat} />
              </div>
              <div>
                <label for="edit-location-lng">Długość geogr.</label>
                <input id="edit-location-lng" type="number" step="0.0001" min="-180" max="180" bind:value={editLocationLng} />
              </div>
            </div>
            {#if editLocationError}
              <p class="add-room-error">{editLocationError}</p>
            {/if}
            <div class="edit-room-actions">
              <button class="room-delete-cancel" onclick={cancelEditLocationDetails} disabled={savingLocationDetails}>
                Anuluj
              </button>
              <button class="add-room-submit" onclick={saveEditLocationDetails} disabled={savingLocationDetails}>
                {savingLocationDetails ? "Zapisywanie..." : "Zapisz zmiany"}
              </button>
            </div>
          </div>
        </div>
      {:else}
        <div
          class="list-panel"
          in:fly={{ x: 320, duration: 400, easing: cubicInOut }}
          out:fly={{ x: 320, duration: 400, easing: cubicInOut }}
        >
          <div class="search-bar">
            <i class="fa-solid fa-magnifying-glass"></i>
            <input type="text" placeholder="Szukaj lokalizacji..." bind:value={searchQuery} />
          </div>

          {#if !loading}
            <div class="location-list">
              {#each filteredLocations as location (location.id)}
                <div
                  class="location-item"
                  id={`location-item-${location.id}`}
                  class:selected={selectedLocationId === location.id}
                >
                  <button class="location-item-main" onclick={() => focusLocation(location)}>
                    <span class="item-blob" aria-hidden="true"></span>
                    <div class="item-icon"><i class="fa-solid fa-building"></i></div>
                    <div class="item-text">
                      <h3>{location.name}</h3>
                      <p>{location.address}</p>
                    </div>
                  </button>
                  <OwnerOnly>
                    <button class="room-edit-btn" onclick={() => startEditLocationDetails(location)} aria-label="Edytuj lokalizację">
                      <i class="fa-solid fa-pen"></i>
                    </button>
                  </OwnerOnly>
                  <button class="details-btn" onclick={() => openDetail(location)}>
                    Szczegóły <i class="fa-solid fa-chevron-right"></i>
                  </button>
                </div>
              {/each}
              {#if filteredLocations.length === 0}
                <p class="detail-placeholder">Brak wyników.</p>
              {/if}
            </div>
          {/if}
        </div>
      {/if}
    {:else}
      <div class="detail-left" transition:fade={{ duration: 250, delay: 150, easing: cubicInOut }}>
        <div class="detail-card">
          <h2>{detailLocation.name}</h2>
          <p class="detail-address"><i class="fa-solid fa-location-dot"></i> {detailLocation.address}</p>
          {#if detailLocation.description}
            <p class="detail-description">{detailLocation.description}</p>
          {/if}
        </div>

        <LocationDetailsCard
          locationId={detailLocation.id}
          {onOpenBusinessInfo}
          {venue}
          resources={detailLocation.resources}
        />

        <div class="detail-card">
          <h3>{wholeMode ? "Pojemność i cena" : capitalize(venue.resource_plural)}</h3>
          {#if wholeMode}
            <p class="whole-hint">Rezerwuje się cały lokal - pokoje wyłączysz lub włączysz w konfiguratorze systemu.</p>
          {/if}
          {#if roomActionError}<p class="add-room-error" role="alert">{roomActionError}</p>{/if}
          {#if specialistsError}<p class="add-room-error" role="alert">{specialistsError}</p>{/if}
          {#if isClinic && editingRoomId !== null && specialistById[editingRoom?.specialist_id]}
            {#key editingRoomId}
              <SpecialistEditor
                specialist={specialistById[editingRoom.specialist_id]}
                {locations}
                onSaved={specialistSaved}
                onCancel={cancelEditRoom}
              />
            {/key}
          {:else if editingRoomId !== null}
            <div class="edit-room-form" transition:slide={{ duration: 250, easing: cubicInOut }}>
              {#if !wholeMode}
                <div class="form-row">
                  <label for="edit-room-name">Nazwa</label>
                  <input id="edit-room-name" type="text" placeholder={NAME_PLACEHOLDERS[venue.type]} bind:value={editRoomName} />
                </div>
              {/if}
              {#if venue.uses_party_size || venue.resource_has_price}
                <div class="form-row form-row-split">
                  {#if venue.uses_party_size}
                    <div>
                      <label for="edit-room-capacity">{capacityLabel}</label>
                      <input id="edit-room-capacity" type="number" min="1" max="20" bind:value={editRoomCapacity} />
                    </div>
                  {/if}
                  {#if venue.resource_has_price}
                    <div>
                      <label for="edit-room-price">Cena za noc</label>
                      <input id="edit-room-price" type="number" min="0" step="0.01" bind:value={editRoomPrice} />
                    </div>
                  {/if}
                </div>
              {/if}
              {#if !wholeMode}
                <div class="form-row">
                  <label for="edit-room-amenities">{descriptionLabel}</label>
                  <input
                    id="edit-room-amenities"
                    type="text"
                    placeholder={descriptionPlaceholder}
                    bind:value={editRoomAmenities}
                  />
                </div>
              {/if}
              {#if editingRoom && cleaningEnabled}
                <div class="form-row">
                  <span class="cleaning-state-label">Stan sprzątania</span>
                  <div class="cleaning-state-toggle" role="group" aria-label="Stan sprzątania">
                    <button
                      type="button"
                      class="cleaning-state-option"
                      class:active={!editingRoom.needs_cleaning}
                      disabled={cleaningStateSaving}
                      onclick={() => setCleaningState(false)}
                    >
                      <i class="fa-solid fa-circle-check"></i> Posprzątany
                    </button>
                    <button
                      type="button"
                      class="cleaning-state-option cleaning-state-dirty"
                      class:active={editingRoom.needs_cleaning}
                      disabled={cleaningStateSaving}
                      onclick={() => setCleaningState(true)}
                    >
                      <i class="fa-solid fa-broom"></i> Do posprzątania
                    </button>
                  </div>
                  <p class="cleaning-state-hint">
                    {editingRoom.needs_cleaning
                      ? "Pokój nie przyjmie pobytu zaczynającego się dziś, dopóki nie zostanie posprzątany. Serwis sprzątający widzi go na swojej liście."
                      : "Pokój jest gotowy na przyjęcie gości."}
                  </p>
                  {#if cleaningStateError}
                    <p class="add-room-error">{cleaningStateError}</p>
                  {/if}
                </div>
              {/if}
              {#if editRoomError}
                <p class="add-room-error">{editRoomError}</p>
              {/if}
              <div class="edit-room-actions">
                <button class="room-delete-cancel" onclick={cancelEditRoom} disabled={savingRoom}>
                  Anuluj
                </button>
                <button class="add-room-submit" onclick={saveEditRoom} disabled={savingRoom}>
                  {savingRoom ? "Zapisywanie..." : "Zapisz zmiany"}
                </button>
              </div>
            </div>
          {:else}
          <div class="room-list">
            {#each detailLocation.resources as room (room.id)}
              <div class="room-item" class:inactive={!room.is_active} class:specialist={isClinic}>
                {#if confirmDeleteRoomId === room.id}
                  <div class="room-delete-overlay" role="alertdialog" aria-label={`Usuwanie: ${room.name}`} transition:fade={{ duration: 180, easing: cubicInOut }}>
                    <span class="room-delete-blob" aria-hidden="true"></span>
                    {#if keepsBookings(room)}
                      <p class="warning">
                        {#if isClinic}
                          {room.name} ma zapisane wizyty ({room.booking_count}). Wizyty zostaną przy tej osobie, a ona
                          będzie nieaktywna i asystent nie umówi do niej nowych.
                        {:else}
                          {room.name} ma zapisane rezerwacje ({room.booking_count}). Zostaną zachowane, a
                          {venue.resource_singular} przejdzie w stan nieaktywny i asystent nie przyjmie tu nowych rezerwacji.
                        {/if}
                      </p>
                    {:else}
                      <p>Usunąć: {room.name}?</p>
                    {/if}
                    <div class="room-delete-overlay-actions">
                      <button class="room-delete-cancel" onclick={cancelDeleteRoom} disabled={deletingRoom}>
                        Anuluj
                      </button>
                      <button
                        class="room-delete-confirm"
                        onclick={() => (keepsBookings(room) ? deactivateRoom(room) : confirmDeleteRoom(room.id))}
                        disabled={deletingRoom}
                      >
                        {deletingRoom ? "Usuwanie..." : "Potwierdź"}
                      </button>
                    </div>
                  </div>
                {/if}
                <div class="room-item-main">
                  <span class="room-status-dot" class:occupied={!!room.current_booking} class:inactive={!room.is_active}></span>
                  <div>
                    <h4>{room.name}</h4>
                    {#if resourceSummary(room)}<p>{resourceSummary(room)}</p>{/if}
                    {#if room.description}
                      <p class="room-amenities">{room.description}</p>
                    {/if}
                    {#if isClinic && specialistHours(room)}
                      <p>{specialistHours(room)}</p>
                      {#if otherPlaces(room)}<p>Także: {otherPlaces(room)}</p>{/if}
                    {/if}
                  </div>
                </div>
                <div class="room-item-actions">
                  {#if room.is_active}
                    <span class="room-status-label" class:occupied={!!room.current_booking}>
                      {room.current_booking ? "Zajęty" : "Wolny"}
                    </span>
                  {:else}
                    <span class="room-status-label room-status-inactive">Nieaktywny</span>
                  {/if}
                  {#if cleaningEnabled && room.is_active && room.needs_cleaning}
                    <span
                      class="room-cleaning-badge"
                      title="Gość się wymeldował - do posprzątania pokój nie przyjmie pobytu zaczynającego się dziś"
                    >
                      <i class="fa-solid fa-broom"></i> Do sprzątania
                    </span>
                  {/if}
                  <OwnerOnly>
                    <button
                      class="room-edit-btn"
                      class:room-power-off={!room.is_active}
                      onclick={() => toggleRoomActive(room)}
                      disabled={togglingRoomId === room.id}
                      title={room.is_active
                        ? "Dezaktywuj (ukryj przed asystentami)"
                        : "Aktywuj"}
                      aria-label={room.is_active ? `Dezaktywuj: ${room.name}` : `Aktywuj: ${room.name}`}
                    >
                      <i class="fa-solid fa-power-off"></i>
                    </button>
                    <button class="room-edit-btn" onclick={() => startEditRoom(room)} aria-label={`Edytuj: ${room.name}`}>
                      <i class="fa-solid fa-pen"></i>
                    </button>
                    {#if !wholeMode}
                      <button
                        class="room-delete-btn"
                        onclick={() => requestDeleteRoom(room.id)}
                        disabled={keepsBookings(room) && !room.is_active}
                        title={keepsBookings(room) && !room.is_active ? `Nieaktywny - zostaje ze względu na zapisane ${isClinic ? "wizyty" : "rezerwacje"}` : undefined}
                        aria-label={`Usuń: ${room.name}`}
                      >
                        <i class="fa-solid fa-trash"></i>
                      </button>
                    {/if}
                  </OwnerOnly>
                </div>
              </div>
            {/each}
            {#if detailLocation.resources.length === 0}
              <p class="detail-placeholder">Brak: {venue.resource_plural}.</p>
            {/if}
          </div>
          {/if}
        </div>

        {#if !wholeMode}
        <div class="detail-card add-room-card">
          <OwnerOnly full>
            <button class="add-room-toggle" onclick={() => (isClinic ? onAddDoctor(detailLocation.id) : toggleAddRoomForm())}>
              <i class="fa-solid {showAddRoomForm ? 'fa-minus' : 'fa-plus'}"></i>
              {showAddRoomForm ? "Anuluj" : ADD_LABELS[venue.type]}
            </button>
          </OwnerOnly>

          {#if showAddRoomForm}
            <div class="add-room-form" transition:slide={{ duration: 250, easing: cubicInOut }}>
              <div class="form-row">
                <label for="new-room-name">Nazwa</label>
                <input id="new-room-name" type="text" placeholder={NAME_PLACEHOLDERS[venue.type]} bind:value={newRoomName} />
              </div>
              {#if venue.uses_party_size || venue.resource_has_price}
                <div class="form-row form-row-split">
                  {#if venue.uses_party_size}
                    <div>
                      <label for="new-room-capacity">{capacityLabel}</label>
                      <input id="new-room-capacity" type="number" min="1" max="20" bind:value={newRoomCapacity} />
                    </div>
                  {/if}
                  {#if venue.resource_has_price}
                    <div>
                      <label for="new-room-price">Cena za noc</label>
                      <input id="new-room-price" type="number" min="0" step="0.01" bind:value={newRoomPrice} />
                    </div>
                  {/if}
                </div>
              {/if}
              <div class="form-row">
                <label for="new-room-amenities">{descriptionLabel}</label>
                <input
                  id="new-room-amenities"
                  type="text"
                  placeholder={descriptionPlaceholder}
                  bind:value={newRoomAmenities}
                />
              </div>
              {#if addRoomError}
                <p class="add-room-error">{addRoomError}</p>
              {/if}
              <button class="add-room-submit" onclick={submitNewRoom} disabled={addingRoom}>
                {addingRoom ? "Dodawanie..." : ADD_LABELS[venue.type]}
              </button>
            </div>
          {/if}
        </div>
        {/if}
      </div>

      <div class="reservation-panel" transition:fade={{ duration: 250, delay: 150, easing: cubicInOut }}>
        <h3>{venue.unit === "night" ? "Aktualna rezerwacja" : "Pierwsza rezerwacja na dziś"}</h3>
        {#if currentReservations.length > 0}
          <div class="reservation-list">
            {#each currentReservations as room (room.id)}
              <div class="reservation-item">
                <div class="reservation-item-main">
                  <i class="fa-solid fa-user"></i>
                  <div>
                    <h4>{capitalizeName(room.current_booking.guest_name)}</h4>
                    {#if !wholeMode}<p>{capitalize(venue.resource_singular)}: {room.name}</p>{/if}
                  </div>
                </div>
                <span class="reservation-dates">
                  {bookingWhen(room.current_booking, venue)}
                </span>
              </div>
            {/each}
          </div>
        {:else}
          <p class="detail-placeholder">Brak aktualnej rezerwacji.</p>
        {/if}
      </div>
    {/if}
  </div>
</div>

<style>
  .whole-hint {
    margin: -4px 0 12px;
    font-size: 13px;
    color: var(--text-500);
  }

  .locations-page {
    width: 100%;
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

  .page-header-text h1 {
    font-size: 34px;
    font-weight: 700;
    margin-bottom: 8px;
  }

  .page-header-text p {
    color: var(--text-500);
    font-size: 16px;
  }

  .back-to-overview {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: none;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 8px 14px;
    color: var(--pink);
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
    margin-bottom: 16px;
    transition: background 0.2s ease, border-color 0.2s ease;
  }

  .back-to-overview:hover {
    background: rgba(255, 82, 162, 0.08);
    border-color: var(--pink);
  }

  .content-layout {
    position: relative;
    z-index: 0;
    height: 600px;
    overflow: hidden;
  }

  .list-actions-row {
    display: flex;
    justify-content: flex-end;
    margin-bottom: 16px;
  }

  .add-location-toggle {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: none;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 9px 16px;
    color: var(--pink);
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.2s ease, border-color 0.2s ease;
  }

  .add-location-toggle:hover {
    background: rgba(255, 82, 162, 0.08);
    border-color: var(--pink);
  }

  .add-location-panel {
    position: absolute;
    z-index: -1;
    top: 0;
    left: calc(50% + 12px);
    width: calc(50% - 12px);
    min-width: 0;
    display: flex;
    flex-direction: column;
    height: 600px;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
    overflow-y: auto;
  }

  .add-location-panel h3 {
    font-size: 15px;
    font-weight: 700;
    margin-bottom: 4px;
  }

  .add-location-hint {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--text-500);
    font-size: 13px;
  }

  .add-location-hint i {
    color: var(--pink);
  }

  .add-location-form {
    display: flex;
    flex-direction: column;
    gap: 12px;
    margin-top: 14px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
  }

  .map-card {
    position: absolute;
    z-index: 0;
    top: 0;
    left: 0;
    width: calc(50% - 12px);
    height: 600px;
    border: 1px solid var(--border);
    border-radius: 12px;
    overflow: hidden;
    transition: top 0.5s cubic-bezier(0.4, 0, 0.2, 1), left 0.5s cubic-bezier(0.4, 0, 0.2, 1),
      width 0.5s cubic-bezier(0.4, 0, 0.2, 1), height 0.5s cubic-bezier(0.4, 0, 0.2, 1);
  }

  .content-layout.detail-mode .map-card {
    top: 0;
    left: calc(50% + 12px);
    width: calc(50% - 12px);
    height: 260px;
  }

  .map-container {
    width: 100%;
    height: 100%;
  }

  .map-container.picking {
    cursor: crosshair;
  }

  .list-panel {
    position: absolute;
    top: 0;
    left: calc(50% + 12px);
    width: calc(50% - 12px);
    min-width: 0;
    display: flex;
    flex-direction: column;
    height: 600px;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
  }

  .search-bar {
    display: flex;
    align-items: center;
    gap: 10px;
    background: var(--surface-3);
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 16px;
    flex-shrink: 0;
  }

  .search-bar i {
    color: var(--text-300);
    font-size: 14px;
  }

  .search-bar input {
    flex: 1;
    border: none;
    background: none;
    outline: none;
    font-size: 14px;
    font-family: inherit;
    color: var(--text-dark);
  }

  .location-list {
    flex: 1;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding-right: 4px;
  }

  .location-item {
    position: relative;
    flex-shrink: 0;
    height: 74px;
    display: flex;
    align-items: center;
    gap: 8px;
    width: 100%;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 10px 12px 14px;
    overflow: hidden;
    transition: transform 0.2s ease, box-shadow 0.2s ease, border-color 0.2s ease;
  }

  .location-item:hover {
    transform: translateX(4px);
    box-shadow: 0 6px 14px rgba(0, 0, 0, 0.06);
    border-color: var(--pink);
  }

  .location-item.selected {
    border-color: var(--pink);
    background: var(--pink-soft);
    box-shadow: 0 6px 14px rgba(255, 82, 162, 0.14);
  }

  .location-item-main {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    gap: 14px;
    flex: 1;
    min-width: 0;
    text-align: left;
    background: none;
    border: none;
    padding: 0;
    font: inherit;
    color: inherit;
    cursor: pointer;
  }

  .details-btn {
    position: relative;
    z-index: 1;
    flex-shrink: 0;
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: none;
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 7px 12px;
    font-size: 12.5px;
    font-weight: 600;
    color: var(--pink);
    white-space: nowrap;
    cursor: pointer;
    transition: background 0.2s ease, border-color 0.2s ease;
  }

  .details-btn:hover {
    background: rgba(255, 82, 162, 0.08);
    border-color: var(--pink);
  }

  .details-btn i {
    font-size: 10px;
  }

  .item-blob {
    position: absolute;
    top: -20px;
    left: -20px;
    width: 70px;
    height: 70px;
    border-radius: 50%;
    background: var(--pink);
    filter: blur(18px);
    opacity: 0.25;
    pointer-events: none;
  }

  .item-icon {
    position: relative;
    z-index: 1;
    flex-shrink: 0;
    width: 38px;
    height: 38px;
    border-radius: 10px;
    background: rgba(255, 82, 162, 0.1);
    color: var(--pink);
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 14px;
  }

  .item-text {
    position: relative;
    z-index: 1;
    min-width: 0;
  }

  .item-text h3 {
    font-size: 15px;
    font-weight: 600;
    margin-bottom: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .item-text p {
    font-size: 12.5px;
    color: var(--text-500);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .detail-placeholder {
    color: var(--text-300);
    font-size: 15px;
  }

  .detail-left {
    position: absolute;
    top: 0;
    left: 0;
    width: calc(50% - 12px);
    height: 600px;
    display: flex;
    flex-direction: column;
    gap: 20px;
    min-width: 0;
    /* Szczegóły, usługi i formularze bywają wyższe niż widok - przewijamy kolumnę zamiast ją ucinać. */
    overflow-y: auto;
    overscroll-behavior: contain;
    padding-right: 6px;
    scrollbar-gutter: stable;
  }

  .detail-card {
    flex-shrink: 0;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
  }

  .detail-card h2 {
    font-size: 22px;
    font-weight: 700;
    margin-bottom: 8px;
  }

  .detail-card h3 {
    font-size: 15px;
    font-weight: 700;
    margin-bottom: 12px;
  }

  .detail-address {
    display: flex;
    align-items: center;
    gap: 8px;
    color: var(--text-500);
    font-size: 13.5px;
    margin-bottom: 10px;
  }

  .detail-address i {
    color: var(--pink);
  }

  .detail-description {
    color: var(--text-700);
    font-size: 14px;
    line-height: 1.5;
  }

  .reservation-panel {
    position: absolute;
    top: 280px;
    left: calc(50% + 12px);
    width: calc(50% - 12px);
    height: 320px;
    min-width: 0;
    display: flex;
    flex-direction: column;
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px 22px;
    overflow: hidden;
  }

  .reservation-panel h3 {
    font-size: 15px;
    font-weight: 700;
    margin-bottom: 12px;
    flex-shrink: 0;
  }

  .reservation-list {
    flex: 1;
    min-height: 0;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding-right: 4px;
  }

  .reservation-item {
    flex-shrink: 0;
    height: 68px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 14px;
    overflow: hidden;
  }

  .reservation-item-main {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }

  .reservation-item-main > i {
    flex-shrink: 0;
    color: var(--pink);
    font-size: 14px;
  }

  .reservation-item-main > div {
    min-width: 0;
  }

  .reservation-item-main h4 {
    font-size: 14px;
    font-weight: 600;
    margin-bottom: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .reservation-item-main p {
    font-size: 12.5px;
    color: var(--text-500);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .reservation-dates {
    flex-shrink: 0;
    font-size: 12px;
    color: var(--text-500);
    white-space: nowrap;
  }

  /* Bez własnego przewijania: przewija się cała kolumna (.detail-left), inaczej wysoka karta szczegółów
     ściska listę do zera. */
  .room-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .room-item {
    position: relative;
    flex-shrink: 0;
    height: 92px;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
    overflow: hidden;
  }

  .room-delete-overlay {
    position: absolute;
    inset: 0;
    z-index: 2;
    display: flex;
    flex-direction: row;
    align-items: center;
    justify-content: flex-end;
    gap: 20px;
    padding: 0 18px;
    background: color-mix(in srgb, var(--surface) 80%, transparent);
    backdrop-filter: blur(4px);
    -webkit-backdrop-filter: blur(4px);
    border-radius: 10px;
    overflow: hidden;
  }

  .room-delete-blob {
    position: absolute;
    top: 50%;
    left: -20px;
    transform: translateY(-50%);
    width: 80px;
    height: 80px;
    border-radius: 50%;
    background: var(--pink);
    filter: blur(20px);
    opacity: 0.4;
    pointer-events: none;
    z-index: 0;
  }

  .room-delete-overlay p {
    position: relative;
    z-index: 1;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-dark);
    white-space: nowrap;
  }

  /* Dłuższe ostrzeżenie: zawija się, a kafelek rośnie razem z nim. */
  .room-delete-overlay p.warning {
    flex: 1;
    white-space: normal;
  }

  .room-item:has(p.warning) {
    height: auto;
    min-height: 132px;
  }

  .room-delete-btn:disabled {
    opacity: 0.4;
    cursor: not-allowed;
  }

  .room-delete-overlay-actions {
    position: relative;
    z-index: 1;
    display: flex;
    align-items: center;
    gap: 8px;
  }

  .room-delete-cancel,
  .room-delete-confirm {
    border: none;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12.5px;
    font-weight: 600;
    cursor: pointer;
    white-space: nowrap;
    transition: opacity 0.2s ease, background 0.2s ease;
  }

  .room-delete-cancel {
    background: none;
    color: var(--text-500);
  }

  .room-delete-cancel:hover {
    color: var(--text-dark);
  }

  .room-delete-confirm {
    background: var(--pink);
    color: white;
  }

  .room-delete-confirm:hover {
    opacity: 0.9;
  }

  .room-delete-cancel:disabled,
  .room-delete-confirm:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .room-item-main {
    display: flex;
    align-items: center;
    gap: 12px;
    min-width: 0;
  }

  /* Godziny pracy bywają długie - kafelek rośnie razem z treścią. */
  .room-item.specialist {
    height: auto;
    min-height: 92px;
  }

  .room-item-main > div {
    min-width: 0;
  }

  .room-status-dot {
    flex-shrink: 0;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: #34c759;
  }

  .room-status-dot.occupied {
    background: var(--pink);
  }

  .room-item-main h4 {
    font-size: 14px;
    font-weight: 600;
    margin-bottom: 2px;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .room-item-main p {
    font-size: 12.5px;
    color: var(--text-500);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .room-amenities {
    margin-top: 2px;
    font-size: 11.5px;
    color: var(--text-300);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
  }

  .room-item-actions {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    gap: 10px;
  }

  .room-status-label {
    font-size: 12px;
    font-weight: 700;
    white-space: nowrap;
    color: var(--green-strong);
  }

  .room-status-label.occupied {
    color: var(--pink);
  }

  .room-item.inactive {
    background: var(--surface-2);
  }

  .room-item.inactive .room-item-main {
    opacity: 0.55;
  }

  .room-status-dot.inactive {
    background: var(--disabled-bg);
  }

  .cleaning-state-label {
    display: block;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
    margin-bottom: 6px;
  }

  .cleaning-state-toggle {
    display: flex;
    gap: 4px;
    background: var(--surface-3);
    border-radius: 10px;
    padding: 4px;
  }

  .cleaning-state-option {
    flex: 1;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 6px;
    background: none;
    border: none;
    border-radius: 8px;
    padding: 9px 8px;
    font-size: 13px;
    font-weight: 600;
    font-family: inherit;
    color: var(--text-500);
    cursor: pointer;
    transition: background-color 0.2s ease, color 0.2s ease;
  }

  .cleaning-state-option.active {
    background: var(--segment-active);
    color: var(--green-strong);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  }

  .cleaning-state-option.cleaning-state-dirty.active {
    color: var(--pink-text);
  }

  .cleaning-state-option:disabled {
    cursor: not-allowed;
    opacity: 0.6;
  }

  .cleaning-state-hint {
    margin-top: 6px;
    font-size: 12px;
    color: var(--text-400);
  }

  .room-cleaning-badge {
    display: inline-flex;
    align-items: center;
    gap: 5px;
    background: var(--pink-soft);
    color: var(--pink-text);
    border-radius: 999px;
    padding: 2px 9px;
    font-size: 11px;
    font-weight: 700;
    white-space: nowrap;
  }

  .room-status-inactive {
    color: var(--text-300);
  }

  .room-power-off {
    color: var(--pink-text);
    border-color: var(--pink-border);
    background: var(--pink-soft);
  }

  .room-edit-btn:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .room-edit-btn,
  .room-delete-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    background: none;
    border: 1px solid var(--border);
    border-radius: 8px;
    color: var(--text-300);
    font-size: 12px;
    cursor: pointer;
    transition: background 0.2s ease, border-color 0.2s ease, color 0.2s ease;
  }

  .room-edit-btn:hover {
    background: rgba(255, 82, 162, 0.08);
    border-color: var(--pink);
    color: var(--pink);
  }

  .room-delete-btn:hover:not(:disabled) {
    background: rgba(220, 38, 38, 0.08);
    border-color: var(--danger);
    color: var(--danger);
  }

  .add-room-toggle {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    width: 100%;
    background: none;
    border: 1px dashed var(--border-gray);
    border-radius: 10px;
    padding: 10px 14px;
    color: var(--pink);
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
    transition: background 0.2s ease, border-color 0.2s ease;
  }

  .add-room-toggle:hover {
    background: rgba(255, 82, 162, 0.06);
    border-color: var(--pink);
  }

  .add-room-form {
    display: flex;
    flex-direction: column;
    gap: 12px;
    margin-top: 14px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
  }

  .edit-room-form {
    display: flex;
    flex-direction: column;
    gap: 12px;
  }

  .edit-room-actions {
    display: flex;
    justify-content: flex-end;
    gap: 10px;
  }

  .edit-room-actions .room-delete-cancel {
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 14px;
  }

  .edit-room-actions .add-room-submit {
    width: auto;
  }

  .form-row {
    display: flex;
    flex-direction: column;
    gap: 5px;
  }

  .form-row-split {
    flex-direction: row;
    gap: 12px;
  }

  .form-row-split > div {
    flex: 1;
    display: flex;
    flex-direction: column;
    gap: 5px;
  }

  .add-room-form label,
  .add-location-form label,
  .edit-room-form label {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-500);
  }

  .add-room-form input,
  .add-location-form input,
  .edit-room-form input {
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    padding: 9px 12px;
    font-size: 13.5px;
    font-family: inherit;
    color: var(--text-dark);
    outline: none;
    transition: border-color 0.2s ease;
  }

  .add-room-form input:focus,
  .add-location-form input:focus,
  .edit-room-form input:focus {
    border-color: var(--pink);
  }

  .add-room-error {
    color: var(--danger);
    font-size: 12.5px;
  }

  .add-room-submit {
    background: var(--pink);
    border: none;
    border-radius: 8px;
    padding: 10px 14px;
    color: white;
    font-size: 13.5px;
    font-weight: 600;
    cursor: pointer;
    transition: opacity 0.2s ease;
  }

  .add-room-submit:hover {
    opacity: 0.9;
  }

  .add-room-submit:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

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

  @media (max-width: 900px) {
    .content-layout {
      position: static;
      height: auto;
      display: flex;
      flex-direction: column;
      gap: 20px;
    }

    .map-card {
      position: static;
      width: 100%;
      height: 340px;
      transition: none;
    }

    .content-layout.detail-mode .map-card {
      width: 100%;
      height: 260px;
    }

    .list-panel,
    .add-location-panel,
    .detail-left,
    .reservation-panel {
      position: static;
      width: 100%;
    }

    .list-panel {
      height: 400px;
    }

    .add-location-panel {
      height: auto;
      overflow-y: visible;
    }

    .detail-left {
      height: auto;
      max-height: none;
      overflow-y: visible;
    }

    .reservation-panel {
      height: auto;
    }
  }

  @media (max-width: 640px) {
    .back-link {
      margin-bottom: 16px;
    }

    .page-header {
      margin-bottom: 18px;
    }

    .page-header-text h1 {
      font-size: 26px;
      line-height: 1.25;
    }

    .page-header-text p {
      font-size: 15px;
    }

    .add-location-toggle,
    .back-to-overview {
      width: 100%;
      justify-content: center;
      padding: 12px 16px;
    }

    .content-layout {
      gap: 14px;
    }

    .map-card {
      height: 300px;
    }

    .content-layout.detail-mode .map-card {
      height: 220px;
    }

    /* Lista o naturalnej wysokości - przewija się cała strona, a nie małe okienko w środku. */
    .list-panel {
      height: auto;
      padding: 14px;
    }

    .location-list {
      overflow-y: visible;
      padding-right: 0;
    }

    .location-item {
      padding: 12px 10px 12px 12px;
    }

    .location-item:hover {
      transform: none;
    }

    .location-item-main {
      gap: 12px;
    }

    /* „Szczegóły” jako sama strzałka - zostaje miejsce na nazwę i adres. */
    .details-btn {
      gap: 0;
      width: 36px;
      height: 36px;
      justify-content: center;
      padding: 0;
      font-size: 0;
    }

    .details-btn i {
      font-size: 12px;
    }

    .room-edit-btn,
    .room-delete-btn {
      flex-shrink: 0;
      width: 36px;
      height: 36px;
      font-size: 13px;
    }

    .add-location-panel,
    .detail-card,
    .reservation-panel {
      padding: 16px 14px;
    }

    .detail-left {
      gap: 14px;
    }

    .detail-card h2 {
      font-size: 20px;
      overflow-wrap: anywhere;
    }

    .detail-address {
      align-items: flex-start;
    }

    .detail-address i {
      margin-top: 4px;
    }

    /* Pokój: dane w pierwszej linii, status i akcje w drugiej. */
    .room-item {
      height: auto;
      flex-direction: column;
      align-items: stretch;
      gap: 10px;
      padding: 12px;
    }

    .room-item:has(p.warning) {
      min-height: 176px;
    }

    .room-delete-overlay:has(p.warning) {
      flex-direction: column;
      align-items: stretch;
      justify-content: center;
      gap: 12px;
    }

    .room-delete-overlay p.warning {
      flex: none;
    }

    .room-delete-overlay:has(p.warning) .room-delete-overlay-actions {
      justify-content: flex-end;
    }

    .room-item-actions {
      flex-wrap: wrap;
      gap: 8px;
    }

    .room-item-actions > button:first-of-type {
      margin-left: auto;
    }

    .room-delete-overlay {
      gap: 12px;
      padding: 0 12px;
    }

    .reservation-list {
      overflow-y: visible;
      padding-right: 0;
    }

    .reservation-item {
      height: auto;
      flex-wrap: wrap;
      gap: 6px 12px;
      padding: 12px;
    }

    .add-room-form input,
    .add-location-form input,
    .edit-room-form input {
      padding: 12px;
    }

    .add-room-submit,
    .add-room-toggle {
      padding: 13px 14px;
    }

    .edit-room-actions > * {
      flex: 1;
    }

    .edit-room-actions .room-delete-cancel {
      padding: 13px 14px;
    }

    .form-row-split > div {
      min-width: 0;
    }

    .form-row-split input {
      width: 100%;
    }
  }
</style>
