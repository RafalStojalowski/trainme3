<script>
  import { onDestroy, tick } from "svelte";
  import { API_BASE } from "../api.js";

  // Test rozmowy w wersji pokazowej - to samo zachowanie co strona testowa w systemie (AssistantTestPage):
  // mowę rozpoznaje przeglądarka, odpowiada model, głos generuje Fish Audio. Rozmowa zapisuje się w historii.
  let { onCallSaved } = $props();

  const SpeechRecognitionApi = window.SpeechRecognition || window.webkitSpeechRecognition;
  const speechSupported = Boolean(SpeechRecognitionApi);

  // Wiadomość: { role, text, llmMs?, ttsMs?, toolCalls? }
  let messages = $state([]);
  let callId = $state(null);
  let remaining = $state(null);
  let loading = $state(true);
  let draft = $state("");
  let interim = $state("");
  let phase = $state("idle"); // "idle" | "thinking" | "speaking"
  let handsFree = $state(false);
  let listening = $state(false);
  let speakEnabled = $state(true);
  let ended = $state(false);
  let error = $state("");
  let transcriptEl = $state();

  // Zwiększany przy resecie - spóźnione odpowiedzi z poprzedniej rozmowy są wtedy pomijane.
  let epoch = 0;
  let greetingSpoken = false;
  let stopRecognition = null;
  let stopPlayback = null;

  let busy = $derived(phase !== "idle");
  let limitReached = $derived(remaining === 0 && callId === null);

  const TOOL_LABELS = {
    check_availability: "Sprawdzenie dostępności",
    create_reservation: "Rezerwacja",
    request_human: "Przekierowanie do człowieka",
    end_call: "Zakończenie rozmowy",
  };

  $effect(() => {
    messages.length;
    interim;
    phase;
    tick().then(() => transcriptEl?.scrollTo({ top: transcriptEl.scrollHeight, behavior: "smooth" }));
  });

  // Komunikaty dla klienta wersji pokazowej - bez szczegółów konfiguracji serwera.
  function errorText(status) {
    if (status === 409) return "Wykorzystano limit rozmów testowych w wersji pokazowej.";
    if (status === 503 || status === 502) return "Rozmowa testowa jest chwilowo niedostępna. Spróbuj za chwilę.";
    return "Coś poszło nie tak. Spróbuj ponownie.";
  }

  async function reset() {
    stopAll();
    const myEpoch = epoch;
    messages = [];
    callId = null;
    interim = "";
    error = "";
    ended = false;
    greetingSpoken = false;
    loading = true;
    try {
      const res = await fetch(`${API_BASE}/api/demo/test/info`, { credentials: "include" });
      if (!res.ok) throw new Error(errorText(res.status));
      const info = await res.json();
      if (myEpoch !== epoch) return;
      remaining = info.remaining_calls;
      messages = [{ role: "assistant", text: info.greeting }];
    } catch (e) {
      if (myEpoch === epoch) error = e.message;
    } finally {
      if (myEpoch === epoch) loading = false;
    }
  }

  reset();

  function stopAll() {
    epoch++;
    handsFree = false;
    stopListening();
    stopAudio();
    phase = "idle";
  }

  // ---- Głos asystenta ----

  function stopAudio() {
    if (stopPlayback) stopPlayback();
  }

  function playBlob(blob) {
    return new Promise((resolve) => {
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      const finish = () => {
        audio.pause();
        URL.revokeObjectURL(url);
        stopPlayback = null;
        resolve();
      };
      stopPlayback = finish;
      audio.onended = finish;
      audio.onerror = finish;
      audio.play().catch(() => {
        error = "Przeglądarka zablokowała odtwarzanie dźwięku. Kliknij na stronie i spróbuj ponownie.";
        finish();
      });
    });
  }

  async function speak(index) {
    const text = messages[index]?.text;
    if (!text) return;
    stopAudio();
    const myEpoch = epoch;
    phase = "speaking";
    try {
      const started = performance.now();
      const res = await fetch(`${API_BASE}/api/demo/test/speech`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: text.slice(0, 1000) }),
      });
      if (!res.ok) throw new Error(errorText(res.status));
      const blob = await res.blob();
      if (myEpoch !== epoch) return;
      messages[index].ttsMs = Math.round(performance.now() - started);
      await playBlob(blob);
    } catch (e) {
      if (myEpoch === epoch) {
        error = e.message;
        handsFree = false;
      }
    } finally {
      if (myEpoch === epoch) phase = "idle";
    }
  }

  // ---- Rozmowa z modelem ----

  async function sendUser(raw) {
    const text = raw.trim().slice(0, 2000);
    if (!text || busy || ended || limitReached) return;
    stopListening();
    error = "";
    messages.push({ role: "user", text });
    await getReply();
  }

  async function getReply() {
    const myEpoch = epoch;
    phase = "thinking";
    try {
      const res = await fetch(`${API_BASE}/api/demo/test/chat`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          call_id: callId,
          messages: messages.filter((m) => m.text).slice(-60).map(({ role, text }) => ({ role, text })),
        }),
      });
      if (!res.ok) throw new Error(errorText(res.status));
      const data = await res.json();
      if (myEpoch !== epoch) return;

      if (callId === null && remaining !== null) remaining = Math.max(0, remaining - 1);
      callId = data.call_id;
      messages.push({ role: "assistant", text: data.reply.trim(), llmMs: data.llm_ms, toolCalls: data.tool_calls });
      ended = data.ended;
      phase = "idle";
      onCallSaved?.();

      const index = messages.length - 1;
      if (speakEnabled && messages[index].text) await speak(index);
      if (myEpoch === epoch && handsFree && !ended) startListening();
    } catch (e) {
      if (myEpoch === epoch) {
        // Wiadomość, na którą nie przyszła odpowiedź, wraca do pola - można ją wysłać ponownie.
        const last = messages[messages.length - 1];
        if (last?.role === "user") {
          messages.pop();
          draft = last.text;
        }
        error = e.message;
        handsFree = false;
        phase = "idle";
      }
    }
  }

  function sendDraft() {
    const text = draft;
    draft = "";
    sendUser(text);
  }

  // ---- Mikrofon (rozpoznawanie mowy w przeglądarce) ----

  function stopListening() {
    if (stopRecognition) stopRecognition();
  }

  function startListening() {
    if (!speechSupported || listening || phase !== "idle" || ended || limitReached) return;

    const recognition = new SpeechRecognitionApi();
    recognition.lang = "pl-PL";
    recognition.interimResults = true;
    recognition.continuous = false;

    let finalText = "";
    let discarded = false;
    stopRecognition = () => {
      discarded = true;
      recognition.abort();
    };

    recognition.onstart = () => {
      listening = true;
      interim = "";
    };
    recognition.onresult = (event) => {
      let partial = "";
      for (let i = event.resultIndex; i < event.results.length; i++) {
        const result = event.results[i];
        if (result.isFinal) finalText += result[0].transcript;
        else partial += result[0].transcript;
      }
      interim = finalText + partial;
    };
    recognition.onerror = (event) => {
      if (event.error === "no-speech" || event.error === "aborted") return;
      handsFree = false;
      error =
        event.error === "not-allowed" || event.error === "service-not-allowed"
          ? "Brak zgody na użycie mikrofonu. Zezwól na niego w ustawieniach przeglądarki."
          : "Nie udało się rozpoznać mowy. Spróbuj ponownie albo wpisz wiadomość.";
    };
    recognition.onend = () => {
      listening = false;
      interim = "";
      stopRecognition = null;
      if (discarded) return;
      if (finalText.trim()) sendUser(finalText);
      else if (handsFree && phase === "idle") startListening();
    };

    try {
      recognition.start();
    } catch {
      stopRecognition = null;
    }
  }

  async function toggleHandsFree() {
    if (handsFree) {
      handsFree = false;
      stopListening();
      return;
    }
    if (!speechSupported) return;
    handsFree = true;
    error = "";
    if (phase !== "idle") return;
    // Prawdziwa rozmowa zaczyna się od powitania asystenta.
    if (!greetingSpoken && speakEnabled && messages.length === 1 && messages[0].role === "assistant") {
      greetingSpoken = true;
      await speak(0);
    }
    if (handsFree) startListening();
  }

  function replay(index) {
    if (phase === "idle") speak(index);
  }

  function formatArgs(args) {
    return Object.entries(args)
      .map(([key, value]) => `${key}: ${value}`)
      .join(", ");
  }

  onDestroy(stopAll);
</script>

<section class="card test-card">
  <div class="head">
    <div>
      <h2><i class="fa-solid fa-comments"></i> Przetestuj rozmowę</h2>
      <p class="muted small">
        Porozmawiaj z asystentem głosem albo pisząc. Rezerwacje przyjęte w rozmowie trafiają od razu do kalendarza.
        {#if remaining !== null}Pozostało rozmów: {remaining}.{/if}
      </p>
    </div>
    <button class="btn-secondary" onclick={reset} disabled={loading}>
      <i class="fa-solid fa-rotate-left"></i> Zacznij od nowa
    </button>
  </div>

  {#if !speechSupported}
    <div class="notice">
      <i class="fa-solid fa-microphone-slash"></i>
      Ta przeglądarka nie obsługuje rozpoznawania mowy - użyj Chrome lub Edge albo pisz wiadomości.
    </div>
  {/if}

  <div class="transcript" bind:this={transcriptEl}>
    {#if loading}
      <p class="muted">Łączenie...</p>
    {/if}
    {#each messages as message, index}
      <div class="bubble-row {message.role}">
        <div class="bubble">
          {#if message.text}{message.text}{:else}<em class="muted">(bez wypowiedzi)</em>{/if}
          {#each message.toolCalls ?? [] as call}
            <details class="tool-call">
              <summary>
                <i class="fa-solid fa-wrench"></i>
                {TOOL_LABELS[call.name] ?? call.name}
                {#if call.name === "create_reservation" && !call.result?.blad}<span class="badge">w kalendarzu</span>{/if}
              </summary>
              <p class="args">{formatArgs(call.args)}</p>
              <pre>{JSON.stringify(call.result, null, 2)}</pre>
            </details>
          {/each}
        </div>
        {#if message.role === "assistant"}
          <div class="bubble-meta">
            <button class="replay" onclick={() => replay(index)} disabled={busy} aria-label="Odtwórz głosem">
              <i class="fa-solid fa-play"></i>
            </button>
            {#if message.llmMs != null}<span>model {message.llmMs} ms</span>{/if}
            {#if message.ttsMs != null}<span>głos {message.ttsMs} ms</span>{/if}
          </div>
        {/if}
      </div>
    {/each}

    {#if interim}
      <div class="bubble-row user"><div class="bubble interim">{interim}…</div></div>
    {/if}
    {#if phase === "thinking"}
      <div class="bubble-row assistant"><div class="bubble typing"><span></span><span></span><span></span></div></div>
    {/if}
    {#if ended}
      <p class="ended-note">Asystent zakończył rozmowę. Zacznij od nowa, aby rozmawiać dalej.</p>
    {/if}
  </div>

  {#if error}<div class="form-error">{error}</div>{/if}
  {#if limitReached}
    <div class="form-error">Wykorzystano limit rozmów testowych w wersji pokazowej.</div>
  {/if}

  <div class="composer">
    <button
      class="mic-btn"
      class:active={handsFree}
      class:listening
      onclick={toggleHandsFree}
      disabled={!speechSupported || ended || loading || limitReached}
      title="Rozmowa głosowa: mów, a asystent odpowie i znów będzie słuchał"
    >
      <i class="fa-solid {handsFree ? 'fa-microphone' : 'fa-microphone-slash'}"></i>
      {#if handsFree}{listening ? "Słucham..." : "Mikrofon włączony"}{:else}Włącz mikrofon{/if}
    </button>
    <input
      class="field-input"
      type="text"
      maxlength="2000"
      placeholder="...albo wpisz wiadomość"
      bind:value={draft}
      disabled={ended || loading || limitReached}
      onkeydown={(e) => e.key === "Enter" && sendDraft()}
    />
    <button class="btn-send" onclick={sendDraft} disabled={busy || ended || loading || limitReached || !draft.trim()}>
      Wyślij
    </button>
  </div>

  <label class="option">
    <input type="checkbox" bind:checked={speakEnabled} />
    Odtwarzaj głos asystenta
  </label>
</section>

<style>
  .head {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    gap: 12px;
  }

  .head h2 i {
    color: var(--pink);
    margin-right: 6px;
  }

  .notice {
    display: flex;
    align-items: center;
    gap: 10px;
    padding: 10px 14px;
    border-radius: 8px;
    background: var(--surface-2);
    font-size: 13px;
  }

  .transcript {
    display: flex;
    flex-direction: column;
    gap: 14px;
    height: 420px;
    overflow-y: auto;
    padding: 4px 6px 4px 0;
  }

  .bubble-row {
    display: flex;
    flex-direction: column;
    gap: 4px;
    max-width: 85%;
  }

  .bubble-row.user {
    align-self: flex-end;
    align-items: flex-end;
  }

  .bubble-row.assistant {
    align-self: flex-start;
  }

  .bubble {
    padding: 10px 14px;
    border-radius: 14px;
    font-size: 15px;
    line-height: 1.45;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
  }

  .bubble-row.assistant .bubble {
    background: var(--surface-2);
    border-bottom-left-radius: 4px;
  }

  .bubble-row.user .bubble {
    background: var(--strong-bg);
    color: var(--on-strong);
    border-bottom-right-radius: 4px;
  }

  .bubble.interim {
    opacity: 0.6;
    font-style: italic;
  }

  .bubble-meta {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 12px;
    color: var(--text-500);
  }

  .replay {
    width: 24px;
    height: 24px;
    border: 1px solid var(--border);
    border-radius: 50%;
    background: none;
    font-size: 9px;
    color: var(--text-500);
    cursor: pointer;
  }

  .replay:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .replay:disabled {
    opacity: 0.5;
    cursor: not-allowed;
  }

  .tool-call {
    margin-top: 8px;
    padding: 6px 10px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface);
    font-size: 12px;
    white-space: normal;
  }

  .tool-call summary {
    cursor: pointer;
    color: var(--text-500);
  }

  .args {
    margin: 6px 0 0;
    color: var(--text-500);
  }

  .tool-call pre {
    margin-top: 6px;
    max-height: 160px;
    overflow: auto;
    font-size: 11px;
    white-space: pre-wrap;
    color: var(--text-800);
  }

  .badge {
    margin-left: 6px;
    padding: 2px 6px;
    border-radius: 999px;
    background: var(--pink-soft);
    color: var(--pink-text);
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
  }

  .typing {
    display: inline-flex;
    gap: 4px;
    align-items: center;
  }

  .typing span {
    width: 7px;
    height: 7px;
    border-radius: 50%;
    background: var(--dot-muted);
    animation: blink 1.2s infinite;
  }

  .typing span:nth-child(2) {
    animation-delay: 0.2s;
  }

  .typing span:nth-child(3) {
    animation-delay: 0.4s;
  }

  @keyframes blink {
    0%,
    80%,
    100% {
      opacity: 0.25;
    }
    40% {
      opacity: 1;
    }
  }

  .ended-note {
    align-self: center;
    font-size: 13px;
    color: var(--text-500);
  }

  .composer {
    display: flex;
    gap: 10px;
    align-items: center;
  }

  .mic-btn {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    flex-shrink: 0;
    padding: 11px 14px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 13px;
    font-weight: 600;
    cursor: pointer;
  }

  .mic-btn.active {
    border-color: var(--pink);
    color: var(--pink);
  }

  .mic-btn.listening i {
    animation: pulse-icon 1.2s infinite;
  }

  @keyframes pulse-icon {
    0%,
    100% {
      opacity: 1;
    }
    50% {
      opacity: 0.35;
    }
  }

  .mic-btn:disabled,
  .btn-send:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .field-input {
    flex: 1;
    min-width: 0;
    padding: 12px 14px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    background: var(--surface);
    color: var(--text-800);
    font-family: inherit;
    font-size: 14px;
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
  }

  .btn-send {
    flex-shrink: 0;
    padding: 12px 18px;
    border: none;
    border-radius: 8px;
    background: var(--strong-bg);
    color: var(--on-strong);
    font-family: inherit;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
  }

  .option {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: var(--text-500);
    cursor: pointer;
  }

  .option input {
    accent-color: var(--pink);
  }

  @media (max-width: 640px) {
    .head {
      flex-direction: column;
    }

    .transcript {
      height: min(420px, 52dvh);
    }

    .composer {
      flex-wrap: wrap;
    }

    .mic-btn {
      flex: 1 1 100%;
      justify-content: center;
    }

    .bubble-row {
      max-width: 95%;
    }
  }
</style>
