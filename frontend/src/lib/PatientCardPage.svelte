<script>
  import { API_BASE } from "./api.js";
  import OwnerOnly from "./OwnerOnly.svelte";
  import { formatDate } from "./format.js";
  import { timeOf } from "./venue.js";

  // Podgląd, edycja i pobranie karty pacjenta. Układ odpowiada szablonowi PDF (backend/app/core/patient_card_pdf.py).
  let { bookingId, onBack } = $props();

  const PATIENT_FIELDS = [
    { key: "full_name", label: "Imię i nazwisko", maxlength: 255, required: true },
    { key: "pesel", label: "PESEL", maxlength: 11, inputmode: "numeric" },
    { key: "birth_date", label: "Data urodzenia", type: "date" },
    { key: "phone", label: "Telefon", type: "tel", maxlength: 20 },
    { key: "email", label: "E-mail", type: "email", maxlength: 254 },
    { key: "address", label: "Adres", maxlength: 300 },
  ];
  const INTERVIEW_FIELDS = [
    { key: "visit_reason", label: "Powód wizyty", maxlength: 1000 },
    { key: "conditions", label: "Choroby przewlekłe", maxlength: 1000 },
    { key: "medications", label: "Przyjmowane leki", maxlength: 1000 },
    { key: "allergies", label: "Alergie", maxlength: 1000 },
  ];
  const NOTES_FIELDS = [{ key: "notes", label: "Uwagi i zalecenia", maxlength: 3000 }];

  let card = $state(null);
  let loading = $state(true);
  let loadError = $state("");

  async function load() {
    loading = true;
    loadError = "";
    if (!bookingId) {
      loadError = "Nie wybrano wizyty. Otwórz kartę z raportu rozmowy.";
      loading = false;
      return;
    }
    try {
      const res = await fetch(`${API_BASE}/api/patient-cards/${bookingId}`, { credentials: "include" });
      if (!res.ok) {
        loadError =
          res.status === 404 || res.status === 422
            ? "Nie znaleziono tej wizyty. Mogła zostać odrzucona albo usunięta."
            : "Nie udało się wczytać karty pacjenta. Odśwież stronę, aby spróbować ponownie.";
        return;
      }
      card = await res.json();
    } catch {
      loadError = "Nie udało się połączyć z serwerem.";
    } finally {
      loading = false;
    }
  }

  load();

  // ---- Edycja ----

  let form = $state(null); // null = podgląd
  let saving = $state(false);
  let saved = $state(false);
  let actionError = $state("");

  let dirty = $derived(
    !!form && !!card && Object.keys(form).some((key) => form[key] !== (card.patient[key] ?? "")),
  );

  function startEdit() {
    form = Object.fromEntries(Object.entries(card.patient).map(([key, value]) => [key, value ?? ""]));
    saved = false;
    actionError = "";
  }

  function confirmDiscard() {
    return !dirty || confirm("Masz niezapisane zmiany w karcie. Odrzucić je?");
  }

  function cancelEdit() {
    if (!confirmDiscard()) return;
    form = null;
    actionError = "";
  }

  function goBack() {
    if (confirmDiscard()) onBack(card?.call_id ?? null);
  }

  $effect(() => {
    if (!dirty) return;
    const warn = (event) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  });

  // "600 100 200" -> "+48600100200" (backend przyjmuje numery w formacie międzynarodowym).
  function normalizePhone(value) {
    const phone = value.replace(/[\s()-]/g, "").replace(/^00/, "+");
    return /^\d{9}$/.test(phone) ? `+48${phone}` : phone;
  }

  function todayIso() {
    const now = new Date();
    return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
  }

  function validationError(data) {
    if (!data.full_name) return "Podaj imię i nazwisko pacjenta.";
    if (data.pesel && !/^\d{11}$/.test(data.pesel)) return "PESEL musi mieć 11 cyfr.";
    if (data.birth_date && (data.birth_date < "1900-01-01" || data.birth_date > todayIso())) {
      return "Sprawdź datę urodzenia.";
    }
    if (data.phone && !/^\+[1-9]\d{6,14}$/.test(data.phone)) return "Sprawdź numer telefonu, np. +48 600 100 200.";
    if (data.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(data.email)) return "Sprawdź adres e-mail.";
    return "";
  }

  async function save(event) {
    event.preventDefault();
    const data = Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()]));
    data.phone = normalizePhone(data.phone);
    actionError = validationError(data);
    if (actionError) return;

    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/patient-cards/${bookingId}`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...data,
          birth_date: data.birth_date || null,
          phone: data.phone || null,
          email: data.email || null,
        }),
      });
      if (!res.ok) {
        actionError =
          res.status === 422
            ? "Sprawdź poprawność danych i spróbuj ponownie."
            : res.status === 404
              ? "Ta wizyta już nie istnieje, więc karty nie można zapisać."
              : "Nie udało się zapisać karty. Spróbuj ponownie.";
        return;
      }
      card = await res.json();
      form = null;
      saved = true;
    } catch {
      actionError = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }

  // ---- PDF ----

  let downloading = $state(false);

  async function downloadPdf() {
    downloading = true;
    actionError = "";
    try {
      const res = await fetch(`${API_BASE}/api/patient-cards/${bookingId}/pdf`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      const url = URL.createObjectURL(await res.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = `karta-pacjenta-${bookingId}.pdf`;
      link.click();
      // Przeglądarka musi zdążyć rozpocząć zapis pliku, zanim zwolnimy pamięć.
      setTimeout(() => URL.revokeObjectURL(url), 10000);
    } catch {
      actionError = "Nie udało się pobrać pliku PDF. Spróbuj ponownie.";
    } finally {
      downloading = false;
    }
  }

  function shown(field) {
    const value = card.patient[field.key];
    return value && field.type === "date" ? formatDate(value) : value;
  }
</script>

{#snippet editableRows(fields, multiline)}
  {#each fields as field (field.key)}
    <div class="row">
      {#if form}
        <label for={`card-${field.key}`}>{field.label}{field.required ? " *" : ""}</label>
        {#if multiline}
          <textarea
            id={`card-${field.key}`}
            rows={field.key === "notes" ? 5 : 2}
            maxlength={field.maxlength}
            bind:value={form[field.key]}
          ></textarea>
        {:else}
          <input
            id={`card-${field.key}`}
            type={field.type ?? "text"}
            inputmode={field.inputmode}
            maxlength={field.maxlength}
            max={field.type === "date" ? todayIso() : undefined}
            autocomplete="off"
            bind:value={form[field.key]}
          />
        {/if}
      {:else}
        <span class="label">{field.label}</span>
        <span class="value" class:empty={!shown(field)}>{shown(field) || "Nie podano"}</span>
      {/if}
    </div>
  {/each}
{/snippet}

<div class="card-page">
  <button type="button" class="back-link" onclick={goBack}><i class="fa-solid fa-arrow-left"></i> Wróć do raportu</button>

  {#if loading}
    <p class="state" role="status"><i class="fa-solid fa-circle-notch spinner"></i> Wczytywanie karty pacjenta...</p>
  {:else if loadError}
    <div class="error-box" role="alert">{loadError}</div>
  {:else}
    <form onsubmit={save} novalidate>
      <div class="toolbar">
        <p class="status" role="status">
          {#if form}
            Edytujesz dane pacjenta.
          {:else if saved}
            <i class="fa-solid fa-check"></i> Zapisano zmiany.
          {:else if card.updated_at}
            Ostatnia zmiana: {new Date(card.updated_at).toLocaleString("pl-PL", { dateStyle: "short", timeStyle: "short" })}
          {:else}
            Karta wypełniona danymi z rezerwacji.
          {/if}
        </p>
        <div class="actions">
          {#if form}
            <button type="button" class="btn-secondary" disabled={saving} onclick={cancelEdit}>Anuluj</button>
            <button type="submit" class="btn-primary" disabled={saving}>
              <i class="fa-solid fa-check"></i> {saving ? "Zapisywanie..." : "Zapisz"}
            </button>
          {:else}
            <OwnerOnly>
              <button type="button" class="btn-secondary" onclick={startEdit}>
                <i class="fa-solid fa-pen"></i> Edytuj
              </button>
            </OwnerOnly>
            <button type="button" class="btn-primary" disabled={downloading} onclick={downloadPdf}>
              <i class="fa-solid fa-download"></i> {downloading ? "Przygotowywanie..." : "Pobierz PDF"}
            </button>
          {/if}
        </div>
      </div>

      {#if actionError}<div class="error-box" role="alert">{actionError}</div>{/if}

      <article class="sheet">
        <header>
          <strong>{card.clinic_name}</strong>
          {#if card.clinic_contact}<span>{card.clinic_contact}</span>{/if}
          <h1>Karta pacjenta</h1>
        </header>

        <section>
          <h2>Dane pacjenta</h2>
          {@render editableRows(PATIENT_FIELDS, false)}
        </section>

        <section>
          <h2>Wizyta</h2>
          <div class="row">
            <span class="label">Termin</span>
            <span class="value">
              {formatDate(card.visit.start_at)}, {timeOf(card.visit.start_at)}-{timeOf(card.visit.end_at)}
            </span>
          </div>
          <div class="row">
            <span class="label">Usługa</span>
            <span class="value" class:empty={!card.visit.service}>{card.visit.service ?? "Nie podano"}</span>
          </div>
          <div class="row"><span class="label">Lekarz</span><span class="value">{card.visit.specialist}</span></div>
          <div class="row"><span class="label">Miejsce</span><span class="value">{card.visit.location}</span></div>
          {#if form}<p class="hint">Dane wizyty pochodzą z rezerwacji - zmienisz je w zakładce Rezerwacje.</p>{/if}
        </section>

        <section>
          <h2>Wywiad</h2>
          {@render editableRows(INTERVIEW_FIELDS, true)}
        </section>

        <section>
          <h2>Uwagi</h2>
          {@render editableRows(NOTES_FIELDS, true)}
        </section>
      </article>
    </form>
  {/if}
</div>

<style>
  .card-page {
    width: 100%;
    max-width: 820px;
    margin: 0 auto;
  }

  .back-link {
    background: none;
    border: none;
    padding: 0;
    margin-bottom: 18px;
    color: var(--text-500);
    font-size: 14px;
    cursor: pointer;
  }

  .back-link:hover {
    color: var(--pink);
  }

  .state {
    padding: 40px 0;
    text-align: center;
    font-size: 14px;
    color: var(--text-500);
  }

  .spinner {
    animation: spin 0.9s linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }

  .toolbar {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    margin-bottom: 16px;
  }

  .status {
    font-size: 14px;
    color: var(--text-500);
  }

  .status i {
    color: var(--green-strong);
  }

  .actions {
    display: flex;
    gap: 8px;
  }

  .btn-primary,
  .btn-secondary {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 8px;
    padding: 11px 18px;
    border-radius: 10px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
    transition: background-color 0.2s ease, border-color 0.2s ease, color 0.2s ease;
  }

  .btn-primary {
    background: var(--strong-bg);
    color: var(--on-strong);
    border: 1px solid transparent;
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--pink);
  }

  .btn-secondary {
    background: var(--surface);
    color: var(--text-800);
    border: 1px solid var(--border-gray);
  }

  .btn-secondary:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  button:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .error-box {
    margin-bottom: 14px;
    padding: 10px 14px;
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    border-radius: 10px;
    font-size: 14px;
  }

  /* Kartka dokumentu */
  .sheet {
    padding: 44px 52px 52px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 6px;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.06);
  }

  .sheet header strong,
  .sheet header span {
    display: block;
    font-size: 14px;
    overflow-wrap: anywhere;
  }

  .sheet header span {
    font-size: 13px;
    color: var(--text-500);
  }

  .sheet h1 {
    margin-top: 18px;
    font-size: 28px;
    font-weight: 700;
    letter-spacing: -0.5px;
  }

  .sheet section {
    margin-top: 24px;
  }

  .sheet h2 {
    padding-bottom: 6px;
    margin-bottom: 6px;
    border-bottom: 1px solid var(--border-gray);
    font-size: 16px;
    font-weight: 600;
  }

  .row {
    display: grid;
    grid-template-columns: 170px minmax(0, 1fr);
    gap: 16px;
    align-items: baseline;
    padding: 6px 0;
    font-size: 14px;
  }

  .label,
  label {
    color: var(--text-500);
    font-size: 13.5px;
  }

  .value {
    white-space: pre-line;
    overflow-wrap: anywhere;
  }

  .value.empty {
    color: var(--text-400);
  }

  .hint {
    margin-top: 6px;
    font-size: 13px;
    color: var(--text-500);
  }

  input,
  textarea {
    width: 100%;
    padding: 9px 12px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    font-size: 14px;
    line-height: 1.5;
  }

  textarea {
    resize: vertical;
  }

  input:focus,
  textarea:focus {
    outline: none;
    border-color: var(--pink);
    box-shadow: 0 0 0 3px rgba(255, 82, 162, 0.12);
  }

  @media (max-width: 640px) {
    .sheet {
      padding: 24px 18px 28px;
    }

    .row {
      grid-template-columns: minmax(0, 1fr);
      gap: 2px;
    }

    .actions {
      width: 100%;
    }

    .actions button {
      flex: 1;
    }
  }
</style>
