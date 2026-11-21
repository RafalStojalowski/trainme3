<script>
  import { API_BASE } from "../api.js";
  import DemoAssistantTest from "./DemoAssistantTest.svelte";
  import DemoCallStats from "./DemoCallStats.svelte";

  // setupMode: część konfiguracji po pierwszym logowaniu - po zapisie przechodzimy do kolejnego kroku (onSaved).
  let { setupMode = false, onSaved, onOpenHistory } = $props();

  // Zmiana odświeża statystyki rozmów po każdej wymianie zdań w teście.
  let statsKey = $state(0);

  // W wersji pokazowej dostępny jest tylko jeden głos (backend i tak zapisuje wyłącznie ten).
  const DEMO_VOICE = "Wojciech";
  // Stały początek każdej rozmowy - informuje, że dzwoniący rozmawia z wirtualnym asystentem.
  const INTRO = "Dzień dobry, z tej strony wirtualny asystent.";
  const DEFAULT_GREETING = "W czym mogę pomóc?";

  let form = $state(null);
  let loading = $state(true);
  let error = $state("");
  let saving = $state(false);
  let saved = $state(false);

  async function load() {
    try {
      const res = await fetch(`${API_BASE}/api/demo/assistant`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      form = await res.json();
    } catch {
      error = "Nie udało się wczytać asystenta.";
    } finally {
      loading = false;
    }
  }

  load();

  async function save(event) {
    event.preventDefault();
    error = "";
    saved = false;
    if (!form.name.trim()) {
      error = "Podaj nazwę asystenta.";
      return;
    }
    saving = true;
    try {
      const res = await fetch(`${API_BASE}/api/demo/assistant`, {
        method: "PUT",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ name: form.name, greeting: form.greeting, traits: form.traits }),
      });
      if (!res.ok) {
        error = "Nie udało się zapisać. Sprawdź długość pól.";
        return;
      }
      form = await res.json();
      saved = true;
      onSaved?.();
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      saving = false;
    }
  }
</script>

<h1 class="page-title">Wirtualny asystent</h1>
<p class="muted">Ustaw, jak asystent wita gości i jak z nimi rozmawia.</p>

{#if loading}
  <p class="muted">Ładowanie...</p>
{:else if !form}
  <div class="form-error">{error}</div>
{:else}
  <form class="card" onsubmit={save}>
    <div class="row">
      <label class="field">
        <span>Nazwa wirtualnego asystenta</span>
        <input type="text" maxlength="255" bind:value={form.name} aria-describedby="name-hint" />
        <span id="name-hint" class="hint">To tylko nazwa pomocnicza dla Ciebie - rozmówca jej nie usłyszy.</span>
      </label>
      <label class="field">
        <span>Głos</span>
        <span class="locked-input">
          <i class="fa-solid fa-lock" aria-hidden="true"></i>
          <input type="text" value={DEMO_VOICE} disabled aria-describedby="voice-hint" />
        </span>
        <span id="voice-hint" class="hint">
          W wersji demonstracyjnej dostępny jest tylko ten głos. W wersji docelowej będzie można dodać własny.
        </span>
      </label>
    </div>

    <label class="field">
      <span>Powitanie</span>
      <input type="text" maxlength="500" bind:value={form.greeting} placeholder={DEFAULT_GREETING} />
      <span class="hint">Zdanie, które asystent powie zaraz po stałym wstępie.</span>
    </label>

    <label class="field">
      <span>Styl i zasady rozmowy</span>
      <textarea rows="5" maxlength="2000" bind:value={form.traits}></textarea>
    </label>

    <div class="preview">
      <span class="preview-title"><i class="fa-solid fa-phone-volume" aria-hidden="true"></i> Tak zacznie się rozmowa</span>
      <div class="speech">
        <span class="avatar" aria-hidden="true"><i class="fa-solid fa-headset"></i></span>
        <div class="bubble">
          <span class="speaker">Wirtualny asystent · głos {DEMO_VOICE}</span>
          <!-- Jedna wypowiedź w jednym dymku: stały wstęp w pierwszej linijce, powitanie w drugiej. -->
          <p class="utterance">
            <span class="part fixed" title="Stała część - nie można jej zmienić">{INTRO}</span>
            <span class="part custom" class:placeholder={!form.greeting.trim()} title="Twoje powitanie - pole „Powitanie”">{form.greeting.trim() || DEFAULT_GREETING}</span>
          </p>
        </div>
      </div>
      <div class="legend">
        <span><span class="swatch fixed" aria-hidden="true"></span> <i class="fa-solid fa-lock" aria-hidden="true"></i> stały wstęp</span>
        <span><span class="swatch custom" aria-hidden="true"></span> Twoje powitanie (pole „Powitanie”)</span>
      </div>
    </div>

    {#if error}<div class="form-error">{error}</div>{/if}
    <div class="actions">
      <button type="submit" class="btn-primary" disabled={saving}>
        {saving ? "Zapisywanie..." : setupMode ? "Zapisz i przejdź dalej" : "Zapisz"}
      </button>
      {#if saved && !setupMode}<span class="saved"><i class="fa-solid fa-circle-check"></i> Zapisano.</span>{/if}
    </div>
  </form>

  <!-- Test rozmowy i statystyki - po konfiguracji (w kreatorze pierwszego logowania tylko ustawienia). -->
  {#if !setupMode}
    <DemoAssistantTest onCallSaved={() => statsKey++} />
    <DemoCallStats refreshKey={statsKey} {onOpenHistory} />
  {/if}
{/if}

<style>
  .hint {
    font-size: 12px;
    font-weight: 400;
    color: var(--text-500);
  }

  .locked-input {
    position: relative;
    display: block;
  }

  .locked-input i {
    position: absolute;
    left: 11px;
    top: 50%;
    transform: translateY(-50%);
    font-size: 12px;
    color: var(--text-500);
  }

  .locked-input input {
    padding-left: 30px !important;
    background: var(--surface-2) !important;
    color: var(--text-500) !important;
    cursor: not-allowed;
  }

  .preview {
    display: flex;
    flex-direction: column;
    gap: 12px;
    padding: 16px 18px;
    border-radius: 12px;
    background: var(--surface-2);
    border: 1px solid var(--border);
  }

  .preview-title {
    font-size: 13px;
    font-weight: 700;
  }

  .preview-title i {
    color: var(--pink);
    margin-right: 6px;
  }

  .speech {
    display: flex;
    align-items: flex-end;
    gap: 10px;
  }

  .avatar {
    flex: none;
    display: grid;
    place-items: center;
    width: 36px;
    height: 36px;
    border-radius: 50%;
    background: var(--pink);
    color: #fff;
    font-size: 15px;
  }

  .bubble {
    position: relative;
    flex: 1;
    min-width: 0;
    padding: 12px 16px;
    border-radius: 16px 16px 16px 4px;
    background: var(--surface);
    border: 1px solid var(--border);
    box-shadow: 0 2px 10px rgba(0, 0, 0, 0.04);
  }

  .speaker {
    display: block;
    margin-bottom: 4px;
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.02em;
    color: var(--text-500);
  }

  .utterance {
    display: flex;
    flex-direction: column;
    gap: 2px;
    margin: 0;
    font-size: 16px;
    line-height: 1.7;
    overflow-wrap: anywhere;
  }

  /* Każda część w osobnej linijce; podkreślenie tylko pod tekstem, nie na całą szerokość dymku. */
  .part {
    width: fit-content;
    max-width: 100%;
    padding-bottom: 1px;
    background-repeat: no-repeat;
    background-position: 0 100%;
    background-size: 100% 2px;
  }

  .part.fixed {
    color: var(--text-500);
    background-image: linear-gradient(var(--border-gray), var(--border-gray));
  }

  .part.custom {
    color: var(--text-800);
    background-image: linear-gradient(var(--pink-border), var(--pink-border));
  }

  .part.custom.placeholder {
    font-style: italic;
    color: var(--text-500);
  }

  .legend {
    display: flex;
    flex-wrap: wrap;
    gap: 6px 18px;
    padding-left: 46px;
    font-size: 12px;
    color: var(--text-500);
  }

  .legend i {
    font-size: 10px;
  }

  .swatch {
    display: inline-block;
    width: 14px;
    height: 3px;
    margin-right: 2px;
    border-radius: 2px;
    vertical-align: middle;
  }

  .swatch.fixed {
    background: var(--border-gray);
  }

  .swatch.custom {
    background: var(--pink-border);
  }
</style>
