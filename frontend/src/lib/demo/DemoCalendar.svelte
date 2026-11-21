<script>
  import { API_BASE } from "../api.js";
  import { capitalizeName, formatDate } from "../format.js";

  const MONTHS = [
    "Styczeń", "Luty", "Marzec", "Kwiecień", "Maj", "Czerwiec",
    "Lipiec", "Sierpień", "Wrzesień", "Październik", "Listopad", "Grudzień",
  ];
  const WEEKDAYS = ["Pn", "Wt", "Śr", "Cz", "Pt", "So", "Nd"];

  // W wersji pokazowej rezerwuje się cały lokal - noc jest wolna albo zajęta.
  let bookings = $state([]);
  let location = $state(null);
  let loading = $state(true);
  let error = $state("");

  function iso(date) {
    return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
  }

  const today = new Date();
  let month = $state(new Date(today.getFullYear(), today.getMonth(), 1));
  let selectedDay = $state(iso(today));

  let form = $state({ guest_name: "", check_in: iso(today), check_out: "" });
  let formOpen = $state(false);
  let formError = $state("");
  let saving = $state(false);

  async function load() {
    try {
      const [bookingsRes, locationRes] = await Promise.all([
        fetch(`${API_BASE}/api/demo/bookings`, { credentials: "include" }),
        fetch(`${API_BASE}/api/demo/location`, { credentials: "include" }),
      ]);
      if (!bookingsRes.ok || !locationRes.ok) throw new Error("load failed");
      bookings = await bookingsRes.json();
      location = await locationRes.json();
    } catch {
      error = "Nie udało się wczytać kalendarza.";
    } finally {
      loading = false;
    }
  }

  load();

  // Siatka miesiąca od poniedziałku; puste pola przed 1. dniem.
  let weeks = $derived.by(() => {
    const year = month.getFullYear();
    const m = month.getMonth();
    const offset = (new Date(year, m, 1).getDay() + 6) % 7;
    const days = new Date(year, m + 1, 0).getDate();
    const cells = [...Array(offset).fill(null), ...Array.from({ length: days }, (_, i) => iso(new Date(year, m, i + 1)))];
    while (cells.length % 7) cells.push(null);
    return Array.from({ length: cells.length / 7 }, (_, i) => cells.slice(i * 7, i * 7 + 7));
  });

  // Gość „zajmuje” noce od przyjazdu do dnia przed wyjazdem.
  function staysOn(day) {
    return bookings.filter((b) => b.check_in <= day && day < b.check_out);
  }

  let dayBookings = $derived(staysOn(selectedDay));

  function shiftMonth(delta) {
    month = new Date(month.getFullYear(), month.getMonth() + delta, 1);
  }

  function openForm() {
    form = { guest_name: "", check_in: selectedDay, check_out: "" };
    formError = "";
    formOpen = true;
  }

  async function addBooking(event) {
    event.preventDefault();
    formError = "";
    if (!form.guest_name.trim()) return (formError = "Podaj imię i nazwisko gościa.");
    if (!form.check_out || form.check_out <= form.check_in) return (formError = "Data wyjazdu musi być późniejsza niż przyjazdu.");
    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/demo/bookings`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(form),
      });
      if (res.status === 409) {
        formError = "Lokal jest już zajęty w tym terminie.";
        return;
      }
      if (!res.ok) {
        formError = "Nie udało się dodać rezerwacji (pobyt może trwać najwyżej 60 nocy).";
        return;
      }
      const saved = await res.json();
      bookings = [...bookings, saved].sort((a, b) => a.check_in.localeCompare(b.check_in));
      formOpen = false;
    } catch {
      formError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }

  async function removeBooking(booking) {
    if (!confirm(`Usunąć rezerwację: ${booking.guest_name}?`)) return;
    try {
      const res = await fetch(`${API_BASE}/api/demo/bookings/${booking.id}`, { method: "DELETE", credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      bookings = bookings.filter((item) => item.id !== booking.id);
    } catch {
      error = "Nie udało się usunąć rezerwacji.";
    }
  }
</script>

<h1 class="page-title">Kalendarz</h1>
<p class="muted">Rezerwacje Twojego lokalu{location ? ` „${location.name}”` : ""}. Zaznaczone dni to zajęte noce.</p>

{#if loading}
  <p class="muted">Ładowanie...</p>
{:else}
  {#if error}<div class="form-error">{error}</div>{/if}
  <div class="layout">
    <section class="card">
      <div class="month-head">
        <button type="button" class="icon-action" onclick={() => shiftMonth(-1)} aria-label="Poprzedni miesiąc"><i class="fa-solid fa-chevron-left"></i></button>
        <h2>{MONTHS[month.getMonth()]} {month.getFullYear()}</h2>
        <button type="button" class="icon-action" onclick={() => shiftMonth(1)} aria-label="Następny miesiąc"><i class="fa-solid fa-chevron-right"></i></button>
      </div>
      <div class="grid">
        {#each WEEKDAYS as label (label)}<span class="weekday">{label}</span>{/each}
        {#each weeks as week, w (w)}
          {#each week as day, d (`${w}-${d}`)}
            {#if day}
              {@const booked = staysOn(day).length > 0}
              <button
                type="button"
                class="day"
                class:today={day === iso(today)}
                class:selected={day === selectedDay}
                class:booked
                onclick={() => (selectedDay = day)}
                aria-label={`${Number(day.slice(8))}${booked ? ", zajęte" : ""}`}
              >
                <span>{Number(day.slice(8))}</span>
              </button>
            {:else}
              <span></span>
            {/if}
          {/each}
        {/each}
      </div>
    </section>

    <section class="card">
      <div class="month-head">
        <h2>{formatDate(selectedDay)}</h2>
        <button type="button" class="btn-secondary" onclick={openForm} disabled={!location}>
          <i class="fa-solid fa-plus"></i> Rezerwacja
        </button>
      </div>

      {#if formOpen}
        <form class="booking-form" onsubmit={addBooking}>
          <label class="field">
            <span>Gość</span>
            <input type="text" maxlength="255" bind:value={form.guest_name} />
          </label>
          <div class="row">
            <label class="field"><span>Przyjazd</span><input type="date" bind:value={form.check_in} /></label>
            <label class="field"><span>Wyjazd</span><input type="date" min={form.check_in} bind:value={form.check_out} /></label>
          </div>
          {#if formError}<div class="form-error">{formError}</div>{/if}
          <div class="actions">
            <button type="submit" class="btn-primary" disabled={saving}>{saving ? "Zapisywanie..." : "Dodaj"}</button>
            <button type="button" class="btn-secondary" onclick={() => (formOpen = false)}>Anuluj</button>
          </div>
        </form>
      {/if}

      {#if dayBookings.length === 0}
        <p class="muted">Lokal jest wolny tej nocy.</p>
      {:else}
        <ul class="list">
          {#each dayBookings as booking (booking.id)}
            <li>
              <div>
                <strong>
                  {capitalizeName(booking.guest_name)}
                  {#if booking.from_call}<span class="from-call" title="Przyjęta przez asystenta w rozmowie testowej"><i class="fa-solid fa-headset"></i> asystent</span>{/if}
                </strong>
                <span class="muted small">{formatDate(booking.check_in)} – {formatDate(booking.check_out)}</span>
              </div>
              <button type="button" class="icon-action" onclick={() => removeBooking(booking)} aria-label={`Usuń rezerwację ${booking.guest_name}`}>
                <i class="fa-solid fa-trash"></i>
              </button>
            </li>
          {/each}
        </ul>
      {/if}
    </section>
  </div>
{/if}

<style>
  .layout {
    display: grid;
    grid-template-columns: 1.3fr 1fr;
    gap: 18px;
    align-items: start;
  }

  .month-head {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }

  .grid {
    display: grid;
    grid-template-columns: repeat(7, minmax(0, 1fr));
    gap: 4px;
  }

  .weekday {
    text-align: center;
    font-size: 12px;
    font-weight: 600;
    color: var(--text-500);
    padding-bottom: 4px;
  }

  .day {
    position: relative;
    aspect-ratio: 1;
    display: flex;
    flex-direction: column;
    align-items: center;
    justify-content: center;
    gap: 2px;
    border: 1px solid var(--border-soft);
    border-radius: 8px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
    cursor: pointer;
  }

  .day.today {
    font-weight: 700;
    border-color: var(--pink-border);
  }

  .day.selected {
    border-color: var(--pink);
    background: var(--pink-soft);
  }

  .day.booked {
    background: var(--pink);
    border-color: var(--pink);
    color: #fff;
    font-weight: 600;
  }

  .day.booked.selected {
    box-shadow: 0 0 0 2px var(--surface), 0 0 0 4px var(--pink);
  }

  .from-call {
    margin-left: 6px;
    padding: 1px 8px;
    border-radius: 999px;
    background: var(--pink-soft);
    color: var(--pink-text);
    font-size: 11px;
    font-weight: 700;
    vertical-align: middle;
  }

  .booking-form {
    display: flex;
    flex-direction: column;
    gap: 10px;
    padding: 14px;
    border-radius: 10px;
    background: var(--surface-2);
    border: 1px solid var(--border);
  }

  .list {
    list-style: none;
    padding: 0;
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 8px;
  }

  .list li {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    padding: 10px 14px;
    border: 1px solid var(--border);
    border-radius: 8px;
  }

  .list li > div {
    display: flex;
    flex-direction: column;
    min-width: 0;
  }

  @media (max-width: 820px) {
    .layout {
      grid-template-columns: minmax(0, 1fr);
    }
  }
</style>
