<script>
  import { onDestroy, tick } from "svelte";
  import { API_BASE } from "./api.js";
  import { isInterruption, splitHeard, withoutEcho } from "./bargeIn.js";
  
  let { onBack } = $props();

  const SpeechRecognitionApi = window.SpeechRecognition || window.webkitSpeechRecognition;
  const speechSupported = Boolean(SpeechRecognitionApi);

  let assistant = $state(null);
  let integrations = $state(null);
  let loading = $state(true);
  let info = $state(null);

  // Wiadomość: { role, text, unheard?, intro?, llmMs?, ttsMs?, toolCalls? }
  // unheard = część wypowiedzi asystenta, której rozmówca nie usłyszał, bo mu przerwał.
  // intro = wstęp z informacją o asystencie i nagrywaniu - jego nie można przerwać.
  let messages = $state([]);
  let draft = $state("");
  let interim = $state("");
  let phase = $state("idle"); // "idle" | "thinking" | "speaking"
  let introPlaying = $state(false);
  let handsFree = $state(false);
  let listening = $state(false);
  let speakEnabled = $state(true);
  let ended = $state(false);
  let error = $state("");
  let transcriptEl = $state();

  // Zwiększany przy zmianie asystenta i resecie - odpowiedzi spóźnione z poprzedniej rozmowy są wtedy pomijane.
  let epoch = 0;
  let greetingSpoken = false;
  let stopRecognition = null;
  let stopPlayback = null;
  // Trwająca wypowiedź asystenta: { index, live, text, audio, cancelled }.
  let speech = null;
  // Trwające nasłuchiwanie: { spoken, heard } - spoken to wypowiedź asystenta, której echo może słyszeć mikrofon.
  let hearing = null;

  let missingIntegrations = $derived(
    integrations
      ? [
          !integrations.gemini && "Google Gemini (GOOGLE_API_KEY)",
          !integrations.fish_audio && "Fish Audio (FISH_AUDIO_API_KEY)",
        ].filter(Boolean)
      : [],
  );
  let busy = $derived(phase !== "idle");

  $effect(() => {
    messages.length;
    interim;
    phase;
    tick().then(() => transcriptEl?.scrollTo({ top: transcriptEl.scrollHeight, behavior: "smooth" }));
  });

  async function errorText(res) {
    const body = await res.json().catch(() => null);
    return typeof body?.detail === "string" ? body.detail : `Błąd serwera (${res.status}).`;
  }

  async function load() {
    try {
      const [assistantsRes, integrationsRes] = await Promise.all([
        fetch(`${API_BASE}/api/assistant`, { credentials: "include" }),
        fetch(`${API_BASE}/api/integrations`, { credentials: "include" }),
      ]);
      if (integrationsRes.ok) integrations = await integrationsRes.json();
      if (assistantsRes.ok) {
        assistant = await assistantsRes.json();
        await restartConversation();
      }
    } finally {
      loading = false;
    }
  }

  load();

  function stopAll() {
    epoch++;
    handsFree = false;
    speech = null;
    introPlaying = false;
    stopListening();
    stopAudio();
    phase = "idle";
  }

  async function restartConversation() {
    stopAll();
    const myEpoch = epoch;
    messages = [];
    info = null;
    interim = "";
    error = "";
    ended = false;
    greetingSpoken = false;

    const res = await fetch(`${API_BASE}/api/assistant/test/info`, { credentials: "include" });
    if (myEpoch !== epoch) return;
    if (!res.ok) {
      error = await errorText(res);
      return;
    }
    info = await res.json();
    messages = [
      { role: "assistant", text: info.intro, intro: true },
      // Pytanie po wstępie - puste, gdy wstęp sam kończy się pytaniem.
      { role: "assistant", text: info.greeting },
    ].filter((message) => message.text);
  }

  // ---- Głos asystenta (Fish Audio) ----

  function stopAudio() {
    if (stopPlayback) stopPlayback();
  }

  function playBlob(blob, run) {
    return new Promise((resolve) => {
      const url = URL.createObjectURL(blob);
      const audio = new Audio(url);
      run.audio = audio;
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

  // live = wypowiedź w trakcie rozmowy; przerwana zostaje w historii tylko do miejsca, które rozmówca usłyszał.
  async function speak(index, live = true) {
    const text = messages[index]?.text;
    if (!text) return;
    stopAudio();
    const myEpoch = epoch;
    const run = { index, live, text, audio: null, cancelled: false };
    speech = run;
    phase = "speaking";
    introPlaying = live && Boolean(messages[index].intro);
    // Mikrofon słucha także teraz (poza wstępem), żeby rozmówca mógł przerwać.
    if (hearing) stopListening();
    else if (handsFree) startListening();
    try {
      const started = performance.now();
      const res = await fetch(`${API_BASE}/api/assistant/test/speech`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text }),
      });
      if (!res.ok) throw new Error(await errorText(res));
      const blob = await res.blob();
      if (myEpoch !== epoch || run.cancelled) return;
      messages[index].ttsMs = Math.round(performance.now() - started);
      await playBlob(blob, run);
    } catch (e) {
      if (myEpoch === epoch && !run.cancelled) {
        error = e.message;
        handsFree = false;
        stopListening();
      }
    } finally {
      if (speech === run) {
        speech = null;
        introPlaying = false;
        phase = "idle";
        // Mikrofon złapał echo asystenta - zaczynamy słuchać od nowa. Inaczej słuchamy dalej bez przerwy.
        if (hearing?.heard) stopListening();
        else if (hearing) hearing.spoken = "";
      }
    }
  }

  /** Rozmówca przerywa: asystent milknie, a w historii zostaje tylko to, co zdążył powiedzieć. */
  function interruptSpeech() {
    const run = speech;
    if (!run) return;
    run.cancelled = true;
    speech = null;
    if (run.live) {
      const { heard, unheard } = splitHeard(run.text, run.audio);
      messages[run.index].text = heard;
      messages[run.index].unheard = unheard;
    }
    stopAudio();
    phase = "idle";
  }

  // ---- Rozmowa z modelem (Gemini) ----

  async function sendUser(raw) {
    const text = raw.trim();
    if (!text || phase === "thinking" || introPlaying || ended) return;
    interruptSpeech();
    stopListening();
    error = "";
    messages.push({ role: "user", text });
    await getReply();
  }

  async function getReply() {
    const myEpoch = epoch;
    phase = "thinking";
    try {
      const res = await fetch(`${API_BASE}/api/assistant/test/chat`, {
        method: "POST",
        credentials: "include",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          messages: messages.filter((m) => m.text).map(({ role, text }) => ({ role, text })),
        }),
      });
      if (!res.ok) throw new Error(await errorText(res));
      const data = await res.json();
      if (myEpoch !== epoch) return;

      messages.push({
        role: "assistant",
        text: data.reply.trim(),
        llmMs: data.llm_ms,
        toolCalls: data.tool_calls,
      });
      ended = data.ended;
      phase = "idle";

      const index = messages.length - 1;
      if (speakEnabled && messages[index].text) await speak(index);
      if (myEpoch === epoch && handsFree && !ended) startListening();
    } catch (e) {
      if (myEpoch === epoch) {
        error = e.message;
        handsFree = false;
        phase = "idle";
      }
    }
  }

  function sendDraft() {
    if (phase === "thinking" || introPlaying) return;
    const text = draft;
    draft = "";
    sendUser(text);
  }

  // ---- Mikrofon (rozpoznawanie mowy w przeglądarce) ----

  function stopListening() {
    if (stopRecognition) stopRecognition();
  }

  function startListening() {
    if (!speechSupported || hearing || phase === "thinking" || introPlaying || ended) return;

    const recognition = new SpeechRecognitionApi();
    recognition.lang = "pl-PL";
    recognition.interimResults = true;
    recognition.continuous = false;

    let finalText = "";
    let discarded = false;
    const session = { spoken: speech?.text ?? "", heard: "" };
    hearing = session;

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
      session.heard = finalText + partial;
      if (speech) {
        if (discarded || !isInterruption(session.heard, session.spoken)) return;
        interruptSpeech();
      }
      interim = withoutEcho(session.heard, session.spoken);
    };
    recognition.onerror = (event) => {
      // Cisza i ręczne przerwanie to normalne zakończenia, nie błędy.
      if (event.error === "no-speech" || event.error === "aborted") return;
      handsFree = false;
      error =
        event.error === "not-allowed" || event.error === "service-not-allowed"
          ? "Brak zgody na użycie mikrofonu. Zezwól na niego w ustawieniach przeglądarki."
          : `Błąd rozpoznawania mowy: ${event.error}`;
    };
    recognition.onend = () => {
      if (hearing !== session) return;
      listening = false;
      interim = "";
      stopRecognition = null;
      hearing = null;
      // Dopóki asystent mówi, nieprzerwany, w finalText jest tylko jego echo.
      const text = discarded || speech ? "" : withoutEcho(finalText, session.spoken);
      if (text) sendUser(text);
      else if (handsFree) startListening();
    };

    try {
      recognition.start();
    } catch {
      stopRecognition = null;
      hearing = null;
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
    if (phase !== "idle") {
      startListening();
      return;
    }

    // Prawdziwa rozmowa zaczyna się od powitania asystenta.
    if (!greetingSpoken && speakEnabled && messages.length > 0 && messages.every((m) => m.role === "assistant")) {
      greetingSpoken = true;
      const myEpoch = epoch;
      const openingLength = messages.length;
      for (let i = 0; i < openingLength; i++) {
        await speak(i);
        // Rozmówca przerwał, wyłączył mikrofon albo zaczął od nowa.
        if (myEpoch !== epoch || !handsFree || messages[i].unheard) return;
      }
    }
    if (handsFree) startListening();
  }

  function replay(index) {
    if (phase === "idle") speak(index, false);
  }

  function formatArgs(args) {
    return Object.entries(args)
      .map(([key, value]) => `${key}: ${value}`)
      .join(", ");
  }

  onDestroy(stopAll);
</script>

<div class="test-page">
  <button class="back-link" onclick={onBack}><i class="fa-solid fa-arrow-left"></i> Wróć do asystentów</button>

  <div class="page-header">
    <h1>Testowanie <span class="highlight">asystentów</span></h1>
    <p>
      Rozmowa bez telefonu: mowę rozpoznaje przeglądarka, odpowiada Gemini, a głos generuje Fish Audio.
      Rezerwacje są tylko symulowane - nic nie trafia do bazy. Po wstępie możesz przerwać asystentowi w pół zdania:
      zacznij mówić (najlepiej w słuchawkach) albo wyślij wiadomość.
    </p>
  </div>

  {#if loading}
    <p class="muted">Ładowanie...</p>
  {:else if !assistant}
    <p class="muted">Nie udało się wczytać asystenta. Odśwież stronę.</p>
  {:else}
    <div class="toolbar">
      <div class="toolbar-field">
        <span class="field-label">Asystent</span>
        <span class="voice-tag"><i class="fa-solid fa-headset"></i> Wirtualny asystent · głos Wojciech</span>
      </div>

      {#if integrations}
        <div class="chips">
          <span class="chip" class:ok={integrations.gemini}><span class="dot"></span> Gemini</span>
          <span class="chip" class:ok={integrations.fish_audio}><span class="dot"></span> Fish Audio</span>
          <span class="chip" class:ok={speechSupported}><span class="dot"></span> Mikrofon w przeglądarce</span>
        </div>
      {/if}
    </div>

    {#if missingIntegrations.length}
      <div class="notice">
        <i class="fa-solid fa-plug-circle-exclamation"></i>
        <span>Brakuje konfiguracji w backend/.env: {missingIntegrations.join(", ")}.</span>
      </div>
    {/if}
    {#if !speechSupported}
      <div class="notice">
        <i class="fa-solid fa-microphone-slash"></i>
        <span>
          Ta przeglądarka nie obsługuje rozpoznawania mowy. Użyj Chrome lub Edge - do tego czasu możesz pisać wiadomości.
        </span>
      </div>
    {/if}
    {#if assistant?.status === "offline"}
      <div class="notice">
        <i class="fa-solid fa-circle-info"></i>
        <span>Ten asystent jest wyłączony (offline) - w tym trybie testowym i tak odpowiada.</span>
      </div>
    {/if}

    <div class="test-layout">
      <section class="chat-card">
        <div class="transcript" bind:this={transcriptEl}>
          {#each messages as message, index}
            <div class="bubble-row {message.role}">
              <div class="bubble">
                {#if message.text}
                  {message.text}
                {:else if !message.unheard}
                  <em class="muted">(bez wypowiedzi)</em>
                {/if}
                {#if message.unheard}
                  <span class="unheard" title="Rozmówca przerwał - tego już nie usłyszał">{message.unheard}</span>
                {/if}

                {#each message.toolCalls ?? [] as call}
                  <details class="tool-call">
                    <summary>
                      <i class="fa-solid fa-wrench"></i>
                      {call.name}({formatArgs(call.args)})
                      {#if call.name === "create_reservation"}
                        <span class="badge">symulacja</span>
                      {/if}
                    </summary>
                    <pre>{JSON.stringify(call.result, null, 2)}</pre>
                  </details>
                {/each}
              </div>

              <div class="bubble-meta">
                {#if message.role === "assistant"}
                  <button class="replay" onclick={() => replay(index)} disabled={busy} aria-label="Odtwórz głosem">
                    <i class="fa-solid fa-play"></i>
                  </button>
                  {#if message.llmMs != null}<span>model {message.llmMs} ms</span>{/if}
                  {#if message.ttsMs != null}<span>głos {message.ttsMs} ms</span>{/if}
                {/if}
              </div>
            </div>
          {/each}

          {#if interim}
            <div class="bubble-row user">
              <div class="bubble interim">{interim}…</div>
            </div>
          {/if}

          {#if phase === "thinking"}
            <div class="bubble-row assistant">
              <div class="bubble typing"><span></span><span></span><span></span></div>
            </div>
          {/if}

          {#if ended}
            <p class="ended-note">Asystent zakończył rozmowę. Zacznij od nowa, aby rozmawiać dalej.</p>
          {/if}
        </div>

        {#if error}
          <div class="form-error">{error}</div>
        {/if}

        <div class="composer">
          <button
            class="mic-btn"
            class:active={handsFree}
            class:listening
            onclick={toggleHandsFree}
            disabled={!speechSupported || ended}
            title="Rozmowa głosowa: mów, a asystent odpowie i znów będzie słuchał"
          >
            <i class="fa-solid {handsFree ? 'fa-microphone' : 'fa-microphone-slash'}"></i>
            {#if handsFree}
              {listening ? "Słucham..." : "Mikrofon włączony"}
            {:else}
              Włącz mikrofon
            {/if}
          </button>

          <input
            class="field-input"
            type="text"
            placeholder="...albo wpisz wiadomość"
            bind:value={draft}
            disabled={ended}
            onkeydown={(e) => e.key === "Enter" && sendDraft()}
          />
          <button class="btn-send" onclick={sendDraft} disabled={phase === "thinking" || introPlaying || ended || !draft.trim()}>Wyślij</button>
        </div>

        <div class="options">
          <label class="option">
            <input type="checkbox" bind:checked={speakEnabled} />
            Odtwarzaj głos asystenta (wyłącz, by testować tylko model)
          </label>
          <button class="btn-outline" onclick={restartConversation}>
            <i class="fa-solid fa-rotate-left"></i> Zacznij od nowa
          </button>
        </div>
      </section>

      <aside class="prompt-card">
        <h4>Powitanie</h4>
        <p>{info ? `${info.intro} ${info.greeting}` : ""}</p>
        <h4>Prompt systemowy</h4>
        <pre>{info?.instructions ?? ""}</pre>
      </aside>
    </div>
  {/if}
</div>

<style>
  .test-page {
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

  .page-header h1 {
    font-size: 34px;
    font-weight: 700;
    margin-bottom: 8px;
  }

  .page-header p {
    color: var(--text-500);
    font-size: 16px;
    max-width: 720px;
  }

  .muted {
    color: var(--text-300);
  }

  .toolbar {
    display: flex;
    align-items: flex-end;
    justify-content: space-between;
    gap: 16px;
    flex-wrap: wrap;
    margin-bottom: 20px;
  }

  .toolbar-field {
    display: flex;
    flex-direction: column;
    gap: 6px;
    min-width: 260px;
  }

  .field-label {
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
  }

  .voice-tag {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    padding: 9px 14px;
    border-radius: 12px;
    border: 1px solid var(--pink-border);
    background: var(--pink-soft);
    color: var(--text-dark);
    font-weight: 600;
    font-size: 14px;
  }

  .voice-tag i {
    color: var(--pink);
  }

  .chips {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-500);
    background: var(--surface-2);
    border: 1px solid var(--border);
    padding: 6px 12px;
    border-radius: 999px;
  }

  .chip .dot {
    width: 9px;
    height: 9px;
    border-radius: 50%;
    background: var(--border-gray);
  }

  .chip.ok .dot {
    background: #22c55e;
  }

  .notice {
    display: flex;
    align-items: center;
    gap: 12px;
    background: var(--amber-soft);
    border: 1px solid var(--amber-border);
    color: var(--amber-text);
    font-size: 14px;
    padding: 12px 16px;
    border-radius: 10px;
    margin-bottom: 16px;
  }

  .test-layout {
    display: grid;
    grid-template-columns: minmax(0, 1.6fr) minmax(0, 1fr);
    gap: 24px;
    align-items: start;
  }

  .chat-card,
  .prompt-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 12px;
    padding: 24px;
  }

  .transcript {
    display: flex;
    flex-direction: column;
    gap: 14px;
    height: 460px;
    overflow-y: auto;
    padding-right: 6px;
    margin-bottom: 16px;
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
    background: var(--surface-3);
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

  .unheard {
    opacity: 0.45;
    text-decoration: line-through;
  }

  .bubble-meta {
    display: flex;
    align-items: center;
    gap: 10px;
    font-size: 12px;
    color: var(--text-300);
  }

  .replay {
    background: none;
    border: 1px solid var(--border);
    border-radius: 50%;
    width: 24px;
    height: 24px;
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
    font-size: 12px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 6px 10px;
  }

  .tool-call summary {
    cursor: pointer;
    color: var(--text-600);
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
    font-size: 10px;
    font-weight: 700;
    text-transform: uppercase;
    background: var(--pink-soft);
    color: var(--pink-text);
    padding: 2px 6px;
    border-radius: 999px;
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
    0%, 80%, 100% {
      opacity: 0.25;
    }
    40% {
      opacity: 1;
    }
  }

  .ended-note {
    align-self: center;
    font-size: 13px;
    color: var(--text-300);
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
    background: var(--surface);
    border: 1px solid var(--border-gray);
    color: var(--text-800);
    font-size: 13px;
    font-weight: 600;
    padding: 11px 14px;
    border-radius: 8px;
    cursor: pointer;
    transition: border-color 0.2s ease, color 0.2s ease;
  }

  .mic-btn.active {
    border-color: var(--pink);
    color: var(--pink);
  }

  .mic-btn.listening i {
    animation: pulse-icon 1.2s infinite;
  }

  @keyframes pulse-icon {
    0%, 100% {
      opacity: 1;
    }
    50% {
      opacity: 0.35;
    }
  }

  .mic-btn:disabled,
  .btn-send:disabled,
  .btn-outline:disabled {
    opacity: 0.6;
    cursor: not-allowed;
  }

  .btn-send {
    flex-shrink: 0;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    padding: 12px 18px;
    border-radius: 8px;
    font-size: 14px;
    font-weight: 600;
    cursor: pointer;
  }

  .btn-send:disabled {
    background: var(--disabled-bg);
  }

  .options {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
    flex-wrap: wrap;
    margin-top: 16px;
  }

  .option {
    display: flex;
    align-items: center;
    gap: 8px;
    font-size: 13px;
    color: var(--text-600);
    cursor: pointer;
  }

  .option input {
    accent-color: var(--pink);
  }

  .btn-outline {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    background: var(--surface);
    border: 1px solid var(--border-gray);
    color: var(--text-800);
    font-size: 13px;
    font-weight: 600;
    padding: 9px 14px;
    border-radius: 8px;
    cursor: pointer;
  }

  .btn-outline:hover:not(:disabled) {
    border-color: var(--pink);
    color: var(--pink);
  }

  .field-input {
    flex: 1;
    min-width: 0;
    padding: 12px 14px;
    border: 1px solid var(--border-gray);
    border-radius: 8px;
    font-size: 14px;
    font-family: inherit;
    color: var(--text-800);
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
    box-shadow: 0 0 0 1px var(--pink);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 8px;
    font-size: 13px;
    margin-bottom: 12px;
  }

  .prompt-card h4 {
    font-size: 12px;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.5px;
    color: var(--text-300);
    margin-bottom: 8px;
  }

  .prompt-card p {
    font-size: 14px;
    color: var(--text-800);
    margin-bottom: 20px;
  }

  .prompt-card pre {
    max-height: 520px;
    overflow: auto;
    font-size: 12px;
    line-height: 1.5;
    white-space: pre-wrap;
    color: var(--text-700);
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px;
  }

  @media (max-width: 1000px) {
    .test-layout {
      grid-template-columns: 1fr;
    }
  }

  @media (max-width: 640px) {
    .back-link {
      margin-bottom: 16px;
    }

    .page-header {
      margin-bottom: 20px;
    }

    .page-header h1 {
      font-size: 26px;
      line-height: 1.25;
    }

    .page-header p {
      font-size: 15px;
    }

    .toolbar {
      align-items: stretch;
      gap: 12px;
      margin-bottom: 16px;
    }

    .toolbar-field {
      min-width: 0;
      width: 100%;
    }

    .notice {
      align-items: flex-start;
      padding: 12px 14px;
      overflow-wrap: anywhere;
    }

    .notice i {
      margin-top: 3px;
    }

    .test-layout {
      gap: 14px;
    }

    .chat-card,
    .prompt-card {
      padding: 16px 14px;
    }

    .transcript {
      height: min(460px, 52dvh);
      padding-right: 2px;
    }

    .composer {
      flex-wrap: wrap;
    }

    /* Mikrofon w osobnym wierszu, pod nim pole wiadomości z przyciskiem wysyłania. */
    .mic-btn {
      flex: 1 1 100%;
      justify-content: center;
      padding: 13px 14px;
      font-size: 14px;
    }

    .btn-send {
      padding: 13px 18px;
    }

    .options {
      align-items: flex-start;
    }

    .btn-outline {
      width: 100%;
      justify-content: center;
      padding: 12px 14px;
    }

    .bubble-row {
      max-width: 95%;
    }

    .replay {
      width: 32px;
      height: 32px;
      font-size: 11px;
    }

    .prompt-card pre {
      max-height: 360px;
    }
  }
</style>
