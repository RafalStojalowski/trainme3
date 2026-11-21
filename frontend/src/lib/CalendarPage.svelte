<script>
  import { fade, fly } from "svelte/transition";
  import { cubicInOut } from "svelte/easing";
  import { API_BASE } from "./api.js";
  import { capitalizeName } from "./format.js";

  // cleaning: widok serwisu sprzątającego - te same pobyty, ale bez danych gości i asystentów.
  // showRoom = false: noclegi bez pokoi - rezerwacja dotyczy całego lokalu, więc nie pokazujemy pokoju.
  let { onBack, cleaning = false, showRoom = true } = $props();

  let reservations = $state([]);
  let loading = $state(true);

  function toISODate(date) {
    const year = date.getFullYear();
    const month = String(date.getMonth() + 1).padStart(2, "0");
    const day = String(date.getDate()).padStart(2, "0");
    return `${year}-${month}-${day}`;
  }

  const today = new Date();
  const todayIso = toISODate(today);

  let cursor = $state(new Date(today.getFullYear(), today.getMonth(), 1));
  let selectedDate = $state(todayIso);
  let highlightedReservationId = $state(null);
  let pickerOpen = $state(false);
  let pickerMode = $state("month"); // "month" | "year"
  let direction = $state(1); // 1 = w przód (kalendarz wjeżdża z prawej), -1 = w tył (z lewej)
  let weeksViewportWidth = $state(0);

  const yearOptions = Array.from({ length: 11 }, (_, i) => today.getFullYear() - 5 + i);

  async function load() {
    loading = true;
    try {
      const res = await fetch(`${API_BASE}${cleaning ? "/api/cleaning/schedule" : "/api/bookings"}`, {
        credentials: "include",
      });
      if (res.ok) {
        // Harmonogram sprzątania podaje room_name, rezerwacje - resource_name; widok korzysta z jednej nazwy.
        reservations = (await res.json()).map((item) => ({ ...item, room_name: item.room_name ?? item.resource_name }));
      }
    } finally {
      loading = false;
    }
  }

  load();

  const weekdayLabels = ["Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd"];
  const monthNames = [
    "Styczeń", "Luty", "Marzec", "Kwiecień", "Maj", "Czerwiec",
    "Lipiec", "Sierpień", "Wrzesień", "Październik", "Listopad", "Grudzień",
  ];

  function buildMonth(date) {
    const year = date.getFullYear();
    const month = date.getMonth();
    const startWeekday = (new Date(year, month, 1).getDay() + 6) % 7; // Pn = 0
    const daysInMonth = new Date(year, month + 1, 0).getDate();

    const cells = [];
    for (let i = 0; i < startWeekday; i++) cells.push(null);
    for (let day = 1; day <= daysInMonth; day++) {
      cells.push({ day, iso: toISODate(new Date(year, month, day)) });
    }
    while (cells.length % 7 !== 0) cells.push(null);

    const weeks = [];
    for (let i = 0; i < cells.length; i += 7) weeks.push(cells.slice(i, i + 7));

    return { weeks, monthLabel: `${monthNames[month]} ${year}` };
  }

  let month = $derived(buildMonth(cursor));

  function reservationsForDate(iso) {
    return reservations.filter((r) => r.check_in <= iso && iso <= r.check_out);
  }

  let monthReservations = $derived.by(() => {
    const year = cursor.getFullYear();
    const monthIndex = cursor.getMonth();
    const firstIso = toISODate(new Date(year, monthIndex, 1));
    const lastIso = toISODate(new Date(year, monthIndex + 1, 0));
    return reservations
      .filter((r) => r.check_in <= lastIso && r.check_out >= firstIso)
      .sort((a, b) => (a.check_in < b.check_in ? -1 : a.check_in > b.check_in ? 1 : 0));
  });

  let highlightedReservation = $derived(
    reservations.find((r) => r.id === highlightedReservationId) ?? null,
  );

  function setCursor(newCursor) {
    const oldTime = cursor.getTime();
    const newTime = newCursor.getTime();
    if (newTime !== oldTime) {
      direction = newTime > oldTime ? 1 : -1;
    }
    cursor = newCursor;
  }

  function prevMonth() {
    setCursor(new Date(cursor.getFullYear(), cursor.getMonth() - 1, 1));
  }

  function nextMonth() {
    setCursor(new Date(cursor.getFullYear(), cursor.getMonth() + 1, 1));
  }

  function goToday() {
    setCursor(new Date(today.getFullYear(), today.getMonth(), 1));
    selectedDate = todayIso;
  }

  function setMonthYear(monthIndex, year) {
    setCursor(new Date(year, monthIndex, 1));
    pickerOpen = false;
  }

  function selectDay(iso) {
    if (!iso) return;
    selectedDate = iso;
    highlightedReservationId = null;
    dayPanelOpen = true;
  }

  // Sprzątający nie widzi gości - nagłówkiem pozycji jest wtedy pokój.
  function itemTitle(reservation) {
    return cleaning ? reservation.room_name : capitalizeName(reservation.guest_name);
  }

  // Co dany pobyt oznacza dla sprzątania w wybranym dniu.
  function cleaningTag(reservation, iso) {
    if (reservation.check_out === iso) return "Wymeldowanie – do posprzątania";
    if (reservation.check_in === iso) return "Przyjazd – pokój musi być gotowy";
    return "Pobyt trwa";
  }

  function closeDayPanel() {
    dayPanelOpen = false;
  }

  let dayPanelOpen = $state(false);
  let selectedDayReservations = $derived(reservationsForDate(selectedDate));

  const weekdayNames = ["niedziela", "poniedziałek", "wtorek", "środa", "czwartek", "piątek", "sobota"];

  function weekdayName(iso) {
    const [year, monthNumber, day] = iso.split("-").map(Number);
    return weekdayNames[new Date(year, monthNumber - 1, day).getDay()];
  }

  function nightsBetween(startIso, endIso) {
    return Math.round((new Date(endIso) - new Date(startIso)) / 86400000);
  }

  const ASSISTANT_COLORS = ["#FF52A2", "#7C5CFC", "#22B8CF", "#FFA94D", "#51CF66", "#5C7CFA"];

  function assistantColor(id) {
    if (id == null) return "#B5B5B5";
    return ASSISTANT_COLORS[id % ASSISTANT_COLORS.length];
  }

  function initials(name) {
    return name
      .split(" ")
      .filter(Boolean)
      .map((part) => part[0])
      .slice(0, 2)
      .join("")
      .toUpperCase();
  }

  $effect(() => {
    if (!dayPanelOpen) return;
    function onKeydown(event) {
      if (event.key === "Escape") closeDayPanel();
    }
    window.addEventListener("keydown", onKeydown);
    return () => window.removeEventListener("keydown", onKeydown);
  });

  function highlightReservation(reservation) {
    highlightedReservationId = reservation.id;
    selectedDate = reservation.check_in;
    const [year, monthNumber] = reservation.check_in.split("-").map(Number);
    setCursor(new Date(year, monthNumber - 1, 1));
  }

  function formatDate(iso) {
    const [year, month, day] = iso.split("-");
    return `${day}.${month}.${year}`;
  }

  function isSameDate(iso, targetIso) {
    return iso === targetIso;
  }

  function isInHighlightedReservation(iso) {
    return highlightedReservation ? highlightedReservation.check_in <= iso && iso <= highlightedReservation.check_out : false;
  }
</script>

<div class="calendar-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do panelu</button>

  <div class="page-header">
    <div class="page-header-text">
      <h1>Kalendarz <span class="highlight">{cleaning ? "sprzątania" : "rezerwacji"}</span></h1>
      <p>
        {cleaning
          ? "Pobyty gości w Twoich obiektach - sprawdź, kiedy pokoje się zwalniają i kiedy muszą być gotowe."
          : "Przeglądaj rezerwacje we wszystkich lokalizacjach i pokojach."}
      </p>
    </div>
  </div>

  {#if loading}
    <p class="loading-text">Ładowanie...</p>
  {:else}
    <div class="calendar-layout">
      <div class="calendar-detail">
        <div class="detail-section">
          <h4>{cleaning ? "Pobyty" : "Rezerwacje"} – {month.monthLabel}</h4>
          {#if monthReservations.length === 0}
            <p class="detail-placeholder">{cleaning ? "Brak pobytów w tym miesiącu." : "Brak rezerwacji w tym miesiącu."}</p>
          {:else}
            <div class="reservation-list">
              {#each monthReservations as reservation}
                <button
                  class="reservation-item reservation-item-clickable"
                  class:reservation-item-active={highlightedReservationId === reservation.id}
                  onclick={() => highlightReservation(reservation)}
                >
                  <div class="reservation-item-header">
                    <span class="reservation-guest">{itemTitle(reservation)}</span>
                    <span class="reservation-dates">
                      {formatDate(reservation.check_in)} – {formatDate(reservation.check_out)}
                    </span>
                  </div>
                  {#if !cleaning && showRoom}
                    <span class="reservation-room">
                      <i class="fa-solid fa-door-open"></i> {reservation.room_name}
                    </span>
                  {/if}
                  <span class="reservation-location">
                    <i class="fa-solid fa-location-dot"></i> {reservation.location_name}
                  </span>
                </button>
              {/each}
            </div>
          {/if}
        </div>
      </div>

      <div class="calendar-card">
        <div class="calendar-nav">
          <button class="nav-btn" onclick={prevMonth} aria-label="Poprzedni miesiąc">
            <i class="fa-solid fa-chevron-left"></i>
          </button>
          <div class="calendar-nav-title">
            <button class="month-year-toggle" onclick={() => (pickerOpen = !pickerOpen)}>
              <h2>{month.monthLabel}</h2>
              <i class="fa-solid fa-chevron-down" class:open={pickerOpen}></i>
            </button>
            <button class="today-link" onclick={goToday}>Dziś</button>

            {#if pickerOpen}
              <button
                class="picker-overlay"
                aria-label="Zamknij wybór miesiąca"
                onclick={() => (pickerOpen = false)}
              ></button>
              <div class="month-year-picker">
                <div class="picker-tabs">
                  <button
                    class="picker-tab"
                    class:active={pickerMode === "month"}
                    onclick={() => (pickerMode = "month")}
                  >
                    Miesiąc
                  </button>
                  <button
                    class="picker-tab"
                    class:active={pickerMode === "year"}
                    onclick={() => (pickerMode = "year")}
                  >
                    Rok
                  </button>
                </div>

                <div class="picker-tiles">
                  {#if pickerMode === "month"}
                    {#each monthNames as name, i}
                      <button
                        class="picker-tile"
                        class:active={cursor.getMonth() === i}
                        onclick={() => setMonthYear(i, cursor.getFullYear())}
                      >
                        {name}
                      </button>
                    {/each}
                  {:else}
                    {#each yearOptions as year}
                      <button
                        class="picker-tile"
                        class:active={cursor.getFullYear() === year}
                        onclick={() => setMonthYear(cursor.getMonth(), year)}
                      >
                        {year}
                      </button>
                    {/each}
                  {/if}
                </div>
              </div>
            {/if}
          </div>
          <button class="nav-btn" onclick={nextMonth} aria-label="Następny miesiąc">
            <i class="fa-solid fa-chevron-right"></i>
          </button>
        </div>

        {#if cleaning}
          <div class="calendar-legend">
            <span><span class="calendar-day-dot"></span> Pobyt gościa</span>
            <span>
              <span class="checkout-badge legend-badge"><i class="fa-solid fa-right-from-bracket"></i>1</span>
              Wymeldowanie – pokój do posprzątania
            </span>
          </div>
        {/if}

        <div class="calendar-grid-weekdays">
          {#each weekdayLabels as label}
            <span>{label}</span>
          {/each}
        </div>

        <div class="calendar-weeks-viewport" bind:clientWidth={weeksViewportWidth}>
          {#key `${cursor.getFullYear()}-${cursor.getMonth()}`}
            <div
              class="calendar-weeks"
              in:fly={{ x: direction * weeksViewportWidth, duration: 300, easing: cubicInOut, opacity: 1 }}
              out:fly={{ x: direction * -weeksViewportWidth, duration: 300, easing: cubicInOut, opacity: 1 }}
            >
              {#each month.weeks as week}
                <div class="calendar-grid-row">
                  {#each week as cell}
                    {#if cell}
                      {@const dayReservations = reservationsForDate(cell.iso)}
                      {@const checkouts = cleaning ? dayReservations.filter((r) => r.check_out === cell.iso).length : 0}
                      <button
                        class="calendar-day"
                        class:has-checkout={checkouts > 0}
                        class:today={isSameDate(cell.iso, todayIso)}
                        class:selected={isSameDate(cell.iso, selectedDate)}
                        class:range-highlight={isInHighlightedReservation(cell.iso)}
                        class:has-reservations={dayReservations.length > 0}
                        onclick={() => selectDay(cell.iso)}
                      >
                        <span class="calendar-day-number">{cell.day}</span>
                        {#if dayReservations.length > 0}
                          <span class="calendar-day-dots">
                            {#each dayReservations.slice(0, 3) as _ignored}
                              <span class="calendar-day-dot"></span>
                            {/each}
                          </span>
                        {/if}
                        {#if checkouts > 0}
                          <span class="checkout-badge" title="Wymeldowania: {checkouts}">
                            <i class="fa-solid fa-right-from-bracket"></i>{checkouts}
                          </span>
                        {/if}
                      </button>
                    {:else}
                      <span class="calendar-day empty"></span>
                    {/if}
                  {/each}
                </div>
              {/each}
            </div>
          {/key}
        </div>
      </div>
    </div>
  {/if}
</div>

{#if dayPanelOpen}
  <button
    type="button"
    class="detail-overlay-backdrop"
    transition:fade={{ duration: 200 }}
    onclick={closeDayPanel}
    aria-label="Zamknij szczegóły"
  ></button>

  <div class="detail-drawer" transition:fly={{ x: 380, duration: 320, easing: cubicInOut }}>
    <span class="detail-blob" aria-hidden="true"></span>

    <button type="button" class="detail-close" onclick={closeDayPanel} aria-label="Zamknij">
      <i class="fa-solid fa-xmark"></i>
    </button>

    <div class="detail-header">
      <span class="detail-eyebrow">{weekdayName(selectedDate)}</span>
      <h2>{formatDate(selectedDate)}</h2>
      <p class="detail-dates">
        {selectedDayReservations.length === 0
          ? cleaning ? "Brak pobytów w tym dniu" : "Brak rezerwacji w tym dniu"
          : `${cleaning ? "Pobyty" : "Rezerwacje"} w tym dniu: ${selectedDayReservations.length}`}
      </p>
    </div>

    {#each selectedDayReservations as r (r.id)}
      <div class="day-reservation">
        <div class="day-reservation-top">
          <span class="reservation-guest">{itemTitle(r)}</span>
          <span class="nights-pill">{nightsBetween(r.check_in, r.check_out)} noc(e)</span>
        </div>
        <span class="reservation-dates">{formatDate(r.check_in)} – {formatDate(r.check_out)}</span>
        {#if cleaning}
          <span class="reservation-location"><i class="fa-solid fa-location-dot"></i> {r.location_name}</span>
          <div class="day-assistant">
            <span class="assistant-name"><i class="fa-solid fa-broom"></i> {cleaningTag(r, selectedDate)}</span>
          </div>
        {:else}
          {#if showRoom}
            <span class="reservation-room"><i class="fa-solid fa-door-open"></i> {r.room_name}</span>
          {/if}
          <span class="reservation-location"><i class="fa-solid fa-location-dot"></i> {r.location_name}</span>
          <div class="day-assistant">
            {#if r.assistant_name}
              <span class="assistant-avatar" style={`background:${assistantColor(r.assistant_id)}`}>
                {initials(r.assistant_name)}
              </span>
              <span class="assistant-name">{r.assistant_name}</span>
            {:else}
              <span class="assistant-avatar assistant-avatar-empty"><i class="fa-solid fa-user-slash"></i></span>
              <span class="assistant-name assistant-name-empty">Rezerwacja ręczna</span>
            {/if}
          </div>
        {/if}
      </div>
    {/each}
  </div>
{/if}

<style>
  .calendar-page {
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
    margin-bottom: 36px;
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

  .loading-text {
    color: var(--text-500);
  }

  .calendar-layout {
    display: grid;
    grid-template-columns: minmax(0, 1fr) minmax(0, 1.7fr);
    gap: 24px;
    align-items: start;
  }

  .calendar-card {
    display: flex;
    flex-direction: column;
    gap: 4px;
    height: max(320px, calc(100vh - 360px));
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 20px;
  }

  .calendar-nav {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin-bottom: 16px;
  }

  .calendar-nav-title {
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 6px;
  }

  .month-year-toggle {
    display: flex;
    align-items: center;
    gap: 8px;
    background: none;
    border: none;
    font: inherit;
    cursor: pointer;
  }

  .month-year-toggle i {
    font-size: 11px;
    color: var(--text-300);
    transition: transform 0.2s ease;
  }

  .month-year-toggle i.open {
    transform: rotate(180deg);
  }

  .calendar-nav-title h2 {
    font-size: 20px;
    font-weight: 700;
    text-transform: capitalize;
  }

  .today-link {
    background: none;
    border: none;
    color: var(--pink);
    font-size: 12px;
    font-weight: 600;
    cursor: pointer;
  }

  .picker-overlay {
    position: fixed;
    inset: 0;
    background: transparent;
    border: none;
    z-index: 20;
    cursor: default;
  }

  .month-year-picker {
    position: absolute;
    top: calc(100% + 10px);
    left: 50%;
    transform: translateX(-50%);
    display: flex;
    flex-direction: column;
    gap: 14px;
    width: 360px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 14px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.08);
    padding: 18px;
    z-index: 21;
  }

  .picker-tabs {
    display: flex;
    background: var(--surface-3);
    border-radius: 10px;
    padding: 4px;
    gap: 4px;
  }

  .picker-tab {
    flex: 1;
    background: none;
    border: none;
    border-radius: 8px;
    padding: 10px 0;
    font-size: 15px;
    font-weight: 600;
    color: var(--text-500);
    font-family: inherit;
    cursor: pointer;
    transition: background-color 0.2s ease, color 0.2s ease;
  }

  .picker-tab.active {
    background: var(--segment-active);
    color: var(--text-dark);
    box-shadow: 0 1px 3px rgba(0, 0, 0, 0.1);
  }

  .picker-tiles {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 10px;
    max-height: 300px;
    overflow-y: auto;
  }

  .picker-tile {
    border: none;
    border-radius: 8px;
    padding: 14px 6px;
    font-size: 15px;
    font-family: inherit;
    color: var(--text-800);
    background: var(--surface);
    cursor: pointer;
    text-transform: capitalize;
    transition: background-color 0.2s ease, color 0.2s ease;
  }

  .picker-tile:hover {
    background: var(--pink-soft-2);
  }

  .picker-tile.active {
    background: var(--pink);
    color: white;
  }

  .nav-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-800);
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
  }

  .nav-btn:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .calendar-grid-weekdays {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 4px;
    margin-bottom: 6px;
  }

  .calendar-grid-weekdays span {
    text-align: center;
    font-size: 11px;
    font-weight: 600;
    color: var(--text-300);
    text-transform: uppercase;
  }

  .calendar-weeks-viewport {
    position: relative;
    flex: 1;
    overflow: hidden;
  }

  .calendar-weeks {
    position: absolute;
    inset: 0;
    display: flex;
    flex-direction: column;
    gap: 4px;
  }

  .calendar-grid-row {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 4px;
    flex: 1;
  }

  .calendar-day {
    position: relative;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 3px;
    height: 100%;
    border-radius: 8px;
    border: 1px solid transparent;
    background: none;
    font-size: 13px;
    color: var(--text-800);
    cursor: pointer;
    transition: background-color 0.2s ease, border-color 0.2s ease;
  }

  .calendar-day.empty {
    cursor: default;
  }

  .calendar-day:not(.empty):hover {
    background-color: var(--pink-soft);
  }

  .calendar-day.today {
    border-color: var(--pink);
    font-weight: 700;
  }

  .calendar-day.range-highlight {
    background-color: var(--pink-soft-2);
  }

  .calendar-day.selected {
    background-color: var(--pink);
    color: white;
  }

  .calendar-day.selected.today {
    border-color: transparent;
  }

  .calendar-day-dots {
    display: flex;
    gap: 3px;
  }

  .calendar-day-dot {
    width: 4px;
    height: 4px;
    border-radius: 50%;
    background: var(--pink);
  }

  .calendar-day.selected .calendar-day-dot {
    background: white;
  }

  /* --- wymeldowania (widok sprzątania) --- */

  .calendar-day.has-checkout:not(.selected) {
    border-color: var(--text-dark);
    border-style: dashed;
  }

  .checkout-badge {
    position: absolute;
    top: 4px;
    right: 4px;
    display: inline-flex;
    align-items: center;
    gap: 4px;
    background: var(--text-dark);
    color: var(--on-strong);
    border-radius: 999px;
    padding: 1px 7px;
    font-size: 10.5px;
    font-weight: 700;
    line-height: 1.5;
  }

  .checkout-badge i {
    font-size: 9px;
  }

  .calendar-day.selected .checkout-badge {
    background: white;
    color: var(--pink);
  }

  .calendar-legend {
    display: flex;
    flex-wrap: wrap;
    gap: 18px;
    font-size: 12.5px;
    color: var(--text-500);
    margin-bottom: 12px;
  }

  .calendar-legend > span {
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }

  .legend-badge {
    position: static;
  }

  .calendar-detail {
    display: flex;
    flex-direction: column;
    gap: 24px;
    height: max(320px, calc(100vh - 360px));
    overflow-y: auto;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 24px;
  }

  .detail-section h4 {
    display: block;
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
    margin-bottom: 12px;
  }

  .detail-placeholder {
    color: var(--text-300);
    font-size: 14px;
  }

  .reservation-list {
    display: flex;
    flex-direction: column;
    gap: 10px;
  }

  .reservation-item {
    display: flex;
    flex-direction: column;
    gap: 4px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px 14px;
    text-align: left;
  }

  .reservation-item-clickable {
    width: 100%;
    font: inherit;
    cursor: pointer;
    transition: border-color 0.2s ease;
  }

  .reservation-item-active {
    border-color: var(--pink);
    background: var(--pink-soft);
  }

  .reservation-item-clickable:hover {
    border-color: var(--pink);
  }

  .reservation-item-header {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 10px;
    flex-wrap: wrap;
  }

  .reservation-guest {
    font-size: 14px;
    font-weight: 700;
    color: var(--text-dark);
  }

  .reservation-dates {
    font-size: 12px;
    font-weight: 600;
    color: var(--text-500);
  }

  .reservation-room,
  .reservation-location {
    font-size: 12px;
    color: var(--text-500);
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }

  .reservation-room i,
  .reservation-location i {
    color: var(--pink);
    font-size: 11px;
  }

  /* --- panel dnia (jak w rezerwacjach) --- */

  .detail-overlay-backdrop {
    position: fixed;
    inset: 0;
    background: var(--scrim);
    border: none;
    z-index: 950;
    cursor: default;
  }

  .detail-drawer {
    position: fixed;
    top: 0;
    right: 0;
    bottom: 0;
    width: min(420px, 100vw);
    background: var(--surface);
    box-shadow: -20px 0 40px rgba(0, 0, 0, 0.12);
    z-index: 951;
    padding: 30px;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 22px;
  }

  .detail-blob {
    position: absolute;
    top: -80px;
    right: -80px;
    width: 250px;
    height: 250px;
    border-radius: 50%;
    background: var(--pink);
    filter: blur(30px);
    opacity: 0.25;
    pointer-events: none;
  }

  .detail-close {
    align-self: flex-end;
    display: flex;
    align-items: center;
    justify-content: center;
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 1px solid var(--border-gray);
    background: var(--surface);
    color: var(--text-500);
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
    position: relative;
    z-index: 1;
  }

  .detail-close:hover {
    border-color: var(--pink);
    color: var(--pink);
  }

  .detail-header {
    position: relative;
    z-index: 1;
  }

  .detail-eyebrow {
    font-size: 11px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
  }

  .detail-header h2 {
    font-size: 26px;
    font-weight: 700;
    margin: 6px 0;
  }

  .detail-dates {
    color: var(--text-500);
    font-size: 14px;
  }

  .day-reservation {
    display: flex;
    flex-direction: column;
    gap: 6px;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 14px 16px;
    position: relative;
    z-index: 1;
  }

  .day-reservation-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 10px;
  }

  .nights-pill {
    background: var(--pink-soft);
    color: var(--pink);
    font-size: 11px;
    font-weight: 700;
    border-radius: 999px;
    padding: 2px 9px;
  }

  .day-assistant {
    display: flex;
    align-items: center;
    gap: 8px;
    margin-top: 4px;
    padding-top: 8px;
    border-top: 1px dashed var(--border-soft);
  }

  .assistant-avatar {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 26px;
    height: 26px;
    border-radius: 50%;
    color: white;
    font-size: 10.5px;
    font-weight: 700;
    flex-shrink: 0;
  }

  .assistant-avatar-empty {
    background: var(--surface-4);
    color: var(--text-300);
  }

  .assistant-name {
    font-size: 12.5px;
    font-weight: 600;
    color: var(--text-700);
  }

  .assistant-name-empty {
    color: var(--text-300);
    font-style: italic;
    font-weight: 500;
  }

  @media (max-width: 900px) {
    .calendar-layout {
      grid-template-columns: minmax(0, 1fr);
    }

    /* Jedna kolumna: najpierw kalendarz, pod nim lista pobytów - oba o naturalnej wysokości. */
    .calendar-card {
      order: -1;
      height: auto;
    }

    .calendar-weeks-viewport {
      flex: none;
      height: 420px;
    }

    .calendar-detail {
      height: auto;
      overflow-y: visible;
    }
  }

  @media (max-width: 640px) {
    .back-link {
      margin-bottom: 16px;
    }

    .page-header {
      margin-bottom: 20px;
    }

    .page-header-text h1 {
      font-size: 26px;
      line-height: 1.25;
    }

    .page-header-text p {
      font-size: 15px;
    }

    .calendar-layout {
      gap: 14px;
    }

    .calendar-card {
      padding: 14px 12px;
    }

    .calendar-nav {
      margin-bottom: 12px;
    }

    .nav-btn {
      width: 40px;
      height: 40px;
    }

    .calendar-nav-title h2 {
      font-size: 18px;
    }

    .today-link {
      padding: 4px 10px;
    }

    .month-year-picker {
      width: min(360px, calc(100vw - 32px));
      padding: 14px;
    }

    .picker-tiles {
      gap: 8px;
    }

    /* Kratki dni zbliżone do kwadratów (7 kolumn, do 6 tygodni). */
    .calendar-weeks-viewport {
      height: auto;
      aspect-ratio: 7 / 6;
    }

    .calendar-day {
      font-size: 14px;
    }

    .calendar-legend {
      gap: 8px 14px;
      font-size: 12px;
    }

    .calendar-day .checkout-badge {
      top: 2px;
      right: 2px;
      padding: 0 5px;
      font-size: 10px;
    }

    .calendar-day .checkout-badge i {
      display: none;
    }

    .calendar-detail {
      padding: 16px;
    }

    /* Panel dnia zajmuje cały ekran, razem z miejscem pod nagłówkiem strony. */
    .detail-overlay-backdrop {
      z-index: 1150;
    }

    .detail-drawer {
      z-index: 1151;
      width: 100vw;
      padding: 18px 18px 28px;
      gap: 16px;
    }

    .detail-close {
      width: 40px;
      height: 40px;
    }

    .detail-header h2 {
      font-size: 24px;
    }
  }
</style>
