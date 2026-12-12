<script>
  import { fly } from "svelte/transition";
  import { API_BASE } from "./api.js";
  import { passwordRules } from "./password.js";

  let { onLoggedIn, leaving = false, theme = "light", onToggleTheme } = $props();

  let mode = $state("login"); // "login" | "register"
  let email = $state("");
  let password = $state("");
  let fullName = $state("");
  let confirmPassword = $state("");
  let submitting = $state(false);
  let error = $state("");

  let rules = $derived(passwordRules(password, { email, fullName }));
  let passwordStrong = $derived(rules.every((rule) => rule.ok));

  function toggleMode() {
    mode = mode === "login" ? "register" : "login";
    error = "";
  }

  async function postJson(url, body) {
    return fetch(`${API_BASE}${url}`, {
      method: "POST",
      credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  }

  async function handleLoginSubmit(event) {
    event.preventDefault();
    error = "";
    submitting = true;

    try {
      const res = await postJson("/api/auth/login", { email, password });
      if (!res.ok) {
        error = "Nieprawidłowy e-mail lub hasło.";
        return;
      }
      onLoggedIn(await res.json());
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      submitting = false;
    }
  }

  async function handleRegisterSubmit(event) {
    event.preventDefault();
    error = "";

    if (!passwordStrong) {
      error = "Hasło jest za słabe. Spełnij wszystkie wymagania pod polem hasła.";
      return;
    }

    if (password !== confirmPassword) {
      error = "Hasła nie są takie same.";
      return;
    }

    submitting = true;

    try {
      const registerRes = await postJson("/api/auth/register", {
        email,
        full_name: fullName,
        password,
      });

      if (!registerRes.ok) {
        error =
          registerRes.status === 409
            ? "Konto z tym adresem e-mail już istnieje."
            : registerRes.status === 422
              ? "Sprawdź, czy adres e-mail jest poprawny, a hasło ma najwyżej 128 znaków."
              : "Nie udało się utworzyć konta. Spróbuj ponownie.";
        return;
      }

      const loginRes = await postJson("/api/auth/login", { email, password });
      if (!loginRes.ok) {
        error = "Konto utworzone, ale logowanie się nie powiodło. Spróbuj zalogować się ręcznie.";
        return;
      }

      onLoggedIn(await loginRes.json());
    } catch {
      error = "Nie udało się połączyć z serwerem.";
    } finally {
      submitting = false;
    }
  }

  let busy = $derived(submitting || leaving);

  // Kompozycja po prawej ma stały rozmiar 680x600 i jest skalowana do dostępnego miejsca.
  let stageWidth = $state(0);
  let stageHeight = $state(0);
  let stageScale = $derived(
    stageWidth && stageHeight ? Math.min(1.4, stageWidth / 740, stageHeight / 640) : 1,
  );

  // Paralaksa: pozycja kursora względem sceny w zakresie -1..1.
  let pointerX = $state(0);
  let pointerY = $state(0);

  function handlePointerMove(event) {
    const rect = event.currentTarget.getBoundingClientRect();
    pointerX = ((event.clientX - rect.left) / rect.width - 0.5) * 2;
    pointerY = ((event.clientY - rect.top) / rect.height - 0.5) * 2;
  }

  function resetPointer() {
    pointerX = 0;
    pointerY = 0;
  }

  // Połączenia podążają za kartami (paralaksa + unoszenie): w każdej klatce odczytujemy
  // aktualne położenie kart i przeliczamy krzywe. Współrzędne w układzie 680x600.
  const CORE = { x: 340, y: 300 };
  // anchor: punkt zaczepienia względem lewego-górnego rogu karty (układ bazowy: left/top z CSS).
  // c1/c2: punkty kontrolne względem początku/końca krzywej.
  const links = [
    { card: "call", base: [0, 34], anchor: [235, 131], fromCard: true, c1: [45, 35], c2: [-40, -60] },
    { card: "booking", base: [420, 112], anchor: [12, 78], fromCard: false, c1: [40, -40], c2: [-32, 20] },
    { card: "calendar", base: [18, 396], anchor: [232, 16], fromCard: false, c1: [-20, 50], c2: [40, -32] },
    { card: "chip", base: [430, 438], anchor: [16, 22], fromCard: false, c1: [40, 50], c2: [-36, -40] },
  ];

  // Środkowe szklane kółko ma promień 56 - linie kończą się na jego brzegu, żeby nie prześwitywały.
  const ORB_RADIUS = 58;

  function lerpPoint(a, b, t) {
    return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
  }

  // Dzieli krzywą Béziera w punkcie t (de Casteljau) i zwraca [lewa, prawa] część.
  function splitCubic([p0, p1, p2, p3], t) {
    const a = lerpPoint(p0, p1, t);
    const b = lerpPoint(p1, p2, t);
    const c = lerpPoint(p2, p3, t);
    const d = lerpPoint(a, b, t);
    const e = lerpPoint(b, c, t);
    const m = lerpPoint(d, e, t);
    return [
      [p0, a, d, m],
      [m, e, c, p3],
    ];
  }

  function cubicPoint([p0, p1, p2, p3], t) {
    const u = 1 - t;
    const w = [u * u * u, 3 * u * u * t, 3 * u * t * t, t * t * t];
    return [
      w[0] * p0[0] + w[1] * p1[0] + w[2] * p2[0] + w[3] * p3[0],
      w[0] * p0[1] + w[1] * p1[1] + w[2] * p2[1] + w[3] * p3[1],
    ];
  }

  // Przycina końcówkę leżącą w środku kółka (koniec krzywej, gdy endsAtCore, inaczej początek).
  function trimToOrbEdge(pts, endsAtCore) {
    const outside = (t) => {
      const [x, y] = cubicPoint(pts, t);
      return Math.hypot(x - CORE.x, y - CORE.y) > ORB_RADIUS;
    };
    // Szukamy t, w którym krzywa przecina okrąg (po stronie karty punkt jest na zewnątrz).
    let lo = endsAtCore ? 0 : 1;
    let hi = endsAtCore ? 1 : 0;
    if (!outside(lo)) return pts;
    for (let i = 0; i < 18; i += 1) {
      const mid = (lo + hi) / 2;
      if (outside(mid)) lo = mid;
      else hi = mid;
    }
    const [left, right] = splitCubic(pts, lo);
    return endsAtCore ? left : right;
  }

  function cubicPath([p0, p1, p2, p3]) {
    const r = (n) => Math.round(n * 10) / 10;
    return `M${r(p0[0])} ${r(p0[1])} C ${r(p1[0])} ${r(p1[1])}, ${r(p2[0])} ${r(p2[1])}, ${r(p3[0])} ${r(p3[1])}`;
  }

  let compEl;
  const cardEls = {};
  const linkEls = [];
  const dotEls = [];

  function updateLinks() {
    if (!compEl) return;
    const compRect = compEl.getBoundingClientRect();
    const scale = compRect.width / 680;
    if (!scale) return;

    const paths = links.map((link) => {
      const el = cardEls[link.card];
      if (!el) return null;
      const rect = el.getBoundingClientRect();
      // Bieżące przesunięcie karty względem jej bazowej pozycji (paralaksa, unoszenie).
      const dx = (rect.left - compRect.left) / scale - link.base[0];
      const dy = (rect.top - compRect.top) / scale - link.base[1];
      const ax = link.base[0] + link.anchor[0] + dx;
      const ay = link.base[1] + link.anchor[1] + dy;
      const core = [CORE.x, CORE.y];
      const card = [ax, ay];
      const pts = link.fromCard
        ? [card, [ax + link.c1[0], ay + link.c1[1]], [CORE.x + link.c2[0], CORE.y + link.c2[1]], core]
        : [core, [CORE.x + link.c1[0], CORE.y + link.c1[1]], [ax + link.c2[0], ay + link.c2[1]], card];
      return cubicPath(trimToOrbEdge(pts, link.fromCard));
    });

    paths.forEach((d, i) => {
      if (!d) return;
      linkEls[i]?.setAttribute("d", d);
      dotEls[i]?.style.setProperty("--path", `path('${d}')`);
    });
  }

  $effect(() => {
    let frame = requestAnimationFrame(function tick() {
      updateLinks();
      frame = requestAnimationFrame(tick);
    });
    return () => cancelAnimationFrame(frame);
  });

  const waveBars = Array.from({ length: 18 }, (_, i) => i);
  const calendarCells = Array.from({ length: 28 }, (_, i) => i);
  const bookedFrom = 9;
  const bookedTo = 12;
</script>

<div class="auth-screen" class:leaving>
  <section class="auth-panel" inert={leaving}>
    <div class="panel-top reveal" style="--i: 0">
      <div class="brand-logo">Train<span class="highlight">Me</span></div>
      <button
        type="button"
        class="theme-toggle"
        onclick={onToggleTheme}
        aria-label={theme === "dark" ? "Włącz jasny motyw" : "Włącz ciemny motyw"}
        title={theme === "dark" ? "Jasny motyw" : "Ciemny motyw"}
      >
        <i class="fa-solid {theme === 'dark' ? 'fa-sun' : 'fa-moon'}"></i>
      </button>
    </div>

    <div class="panel-body">
      {#if mode === "login"}
        <div class="form-wrap" in:fly={{ y: 14, duration: 380 }}>
          <h1 class="auth-title reveal" style="--i: 1">Zaloguj się do <span class="highlight">Train.me</span></h1>
          <p class="auth-subtitle reveal" style="--i: 2">Miło Cię znowu widzieć.</p>

          {#if error}
            <div class="form-error" role="alert">{error}</div>
          {/if}

          <form onsubmit={handleLoginSubmit}>
            <div class="form-field reveal" style="--i: 3">
              <label for="login-email">Adres e-mail</label>
              <input
                id="login-email"
                class="field-input"
                type="email"
                bind:value={email}
                required
                autocomplete="email"
              />
            </div>
            <div class="form-field reveal" style="--i: 4">
              <label for="login-password">Hasło</label>
              <input
                id="login-password"
                class="field-input"
                type="password"
                bind:value={password}
                required
                minlength="8"
                autocomplete="current-password"
              />
            </div>
            <button class="btn-primary reveal" style="--i: 5" type="submit" disabled={busy}>
              {#if busy}
                <span class="spinner" aria-hidden="true"></span> Chwila...
              {:else}
                Zaloguj się <i class="fa-solid fa-arrow-right"></i>
              {/if}
            </button>
          </form>

          <button class="btn-link reveal" style="--i: 6" type="button" onclick={toggleMode}>
            Stwórz nowe konto
          </button>
        </div>
      {:else}
        <div class="form-wrap" in:fly={{ y: 14, duration: 380 }}>
          <h1 class="auth-title">Dołącz do <span class="highlight">Train.me</span></h1>
          <p class="auth-subtitle">Załóż konto w kilka sekund.</p>

          {#if error}
            <div class="form-error" role="alert">{error}</div>
          {/if}

          <form onsubmit={handleRegisterSubmit}>
            <div class="form-field">
              <label for="register-email">Adres e-mail</label>
              <input
                id="register-email"
                class="field-input"
                type="email"
                bind:value={email}
                required
                autocomplete="email"
              />
            </div>
            <div class="form-field">
              <label for="register-fullname">Imię i nazwisko</label>
              <input
                id="register-fullname"
                class="field-input"
                type="text"
                bind:value={fullName}
                required
                autocomplete="name"
              />
            </div>
            <div class="form-field">
              <label for="register-password">Hasło</label>
              <input
                id="register-password"
                class="field-input"
                type="password"
                bind:value={password}
                required
                autocomplete="new-password"
                aria-describedby="register-password-rules"
              />
              <ul class="password-rules" id="register-password-rules">
                {#each rules as rule (rule.key)}
                  <li class:ok={rule.ok}>
                    <i class="{rule.ok ? 'fa-solid fa-circle-check' : 'fa-regular fa-circle'}" aria-hidden="true"></i>
                    {rule.label}<span class="sr-only">{rule.ok ? " - spełnione" : " - niespełnione"}</span>
                  </li>
                {/each}
              </ul>
            </div>
            <div class="form-field">
              <label for="register-confirm-password">Powtórz hasło</label>
              <input
                id="register-confirm-password"
                class="field-input"
                type="password"
                bind:value={confirmPassword}
                required
                autocomplete="new-password"
              />
            </div>
            <button class="btn-primary" type="submit" disabled={busy}>
              {#if busy}
                <span class="spinner" aria-hidden="true"></span> Chwila...
              {:else}
                Zarejestruj się <i class="fa-solid fa-arrow-right"></i>
              {/if}
            </button>
          </form>

          <button class="btn-link" type="button" onclick={toggleMode}>Masz już konto? Zaloguj się</button>
        </div>
      {/if}
    </div>
  </section>

  <section
    class="stage"
    role="presentation"
    style="--mx: {pointerX}; --my: {pointerY}"
    onpointermove={handlePointerMove}
    onpointerleave={resetPointer}
  >
    <div class="stage-bg" aria-hidden="true">
      <span class="orb orb-1"></span>
      <span class="orb orb-2"></span>
      <span class="orb orb-3"></span>
      <span class="grid"></span>
      <span class="grain"></span>
    </div>

    <div class="comp-area" aria-hidden="true" bind:clientWidth={stageWidth} bind:clientHeight={stageHeight}>
      <div class="comp-scale" style="transform: scale({stageScale})">
        <div class="comp" bind:this={compEl}>
          <svg class="comp-svg" viewBox="0 0 680 600">
            <defs>
              <linearGradient id="auth-line" x1="0" y1="0" x2="1" y2="1">
                <stop offset="0" stop-color="#ff52a2" stop-opacity="0.9" />
                <stop offset="1" stop-color="#8b5cf6" stop-opacity="0.5" />
              </linearGradient>
            </defs>

            <path bind:this={linkEls[0]} class="link" style="--delay: 0.9s" pathLength="1" d="M235 165 C 280 200, 300 240, 340 300" />
            <path bind:this={linkEls[1]} class="link" style="--delay: 1.05s" pathLength="1" d="M340 300 C 380 260, 400 210, 432 190" />
            <path bind:this={linkEls[2]} class="link" style="--delay: 1.2s" pathLength="1" d="M340 300 C 320 350, 290 380, 250 412" />
            <path bind:this={linkEls[3]} class="link" style="--delay: 1.35s" pathLength="1" d="M340 300 C 380 350, 410 420, 446 460" />
          </svg>

          <span bind:this={dotEls[0]} class="pulse-dot" style="--path: path('M235 165 C 280 200, 300 240, 340 300'); --delay: 0s"></span>
          <span bind:this={dotEls[1]} class="pulse-dot" style="--path: path('M340 300 C 380 260, 400 210, 432 190'); --delay: 2s"></span>
          <span bind:this={dotEls[2]} class="pulse-dot" style="--path: path('M340 300 C 320 350, 290 380, 250 412'); --delay: 4s"></span>
          <span bind:this={dotEls[3]} class="pulse-dot" style="--path: path('M340 300 C 380 350, 410 420, 446 460'); --delay: 6s"></span>

          <div class="core">
            <span class="core-orb"><span class="core-logo">Train<span>Me</span></span></span>
          </div>

          <div bind:this={cardEls.call} class="card card-call float" style="--d: 26; --delay: 0.5s; --fd: 7s">
            <div class="card-head">
              <span class="card-icon"><i class="fa-solid fa-phone-volume"></i></span>
              <div>
                <strong>Rozmowa z gościem</strong>
                <small>Asystent odpowiada</small>
              </div>
              <span class="live"><span></span>LIVE</span>
            </div>
            <div class="wave">
              {#each waveBars as bar}
                <span style="--b: {bar}"></span>
              {/each}
            </div>
          </div>

          <div bind:this={cardEls.booking} class="card card-booking float" style="--d: 38; --delay: 0.65s; --fd: 8s">
            <div class="card-head">
              <svg class="check" viewBox="0 0 36 36">
                <circle cx="18" cy="18" r="15" pathLength="1" />
                <path d="M11 18.5 l5 5 l9.5 -10.5" pathLength="1" />
              </svg>
              <div>
                <strong>Rezerwacja potwierdzona</strong>
                <small>Pokój 204 · 2 noce</small>
              </div>
            </div>
            <div class="progress"><span></span></div>
            <div class="skeleton-row">
              <span></span>
              <span></span>
            </div>
          </div>

          <div bind:this={cardEls.calendar} class="card card-calendar float" style="--d: 32; --delay: 0.8s; --fd: 7.5s">
            <div class="calendar-head">
              <strong>Kalendarz</strong>
              <small>4 noce</small>
            </div>
            <div class="calendar-grid">
              {#each calendarCells as cell}
                <span
                  class:booked={cell >= bookedFrom && cell <= bookedTo}
                  class:first={cell === bookedFrom}
                  class:last={cell === bookedTo}
                  style="--k: {cell - bookedFrom}"
                ></span>
              {/each}
            </div>
          </div>

          <div bind:this={cardEls.chip} class="chip-slot float" style="--d: 46; --delay: 0.95s; --fd: 6.5s">
            <div class="chip">
              <span class="chip-icon"><i class="fa-solid fa-wand-magic-sparkles"></i></span>
              Pokój gotowy na przyjazd
            </div>
          </div>
        </div>
      </div>
    </div>

    <div class="caption">
      <span class="eyebrow"><span>Train.me</span></span>
      <h2>
        <span class="line"><span style="--l: 0">Cały Twój biznes</span></span>
        <span class="line"><span style="--l: 1"><em>w jednym miejscu.</em></span></span>
      </h2>
    </div>
  </section>
</div>

<style>
  .auth-screen {
    --ease-out: cubic-bezier(0.16, 1, 0.3, 1);
    --ease-in-out: cubic-bezier(0.83, 0, 0.17, 1);

    position: fixed;
    inset: 0;
    z-index: 500;
    display: grid;
    grid-template-columns: minmax(400px, 36%) 1fr;
    background: var(--surface);
    text-align: left;
    overflow: hidden;
  }

  /* ---------- Lewa kolumna: formularz ---------- */

  .auth-panel {
    display: flex;
    flex-direction: column;
    padding: 36px clamp(28px, 4vw, 64px);
    overflow-y: auto;
    transition: opacity 0.5s ease, transform 0.7s var(--ease-in-out), filter 0.5s ease;
  }

  .auth-screen.leaving .auth-panel {
    opacity: 0;
    transform: translateX(-48px);
    filter: blur(6px);
  }

  .panel-top {
    display: flex;
    align-items: center;
    justify-content: space-between;
  }

  .brand-logo {
    font-size: 22px;
    font-weight: 700;
    letter-spacing: -0.5px;
  }

  .theme-toggle {
    width: 34px;
    height: 34px;
    border-radius: 50%;
    border: 1px solid var(--border);
    background: none;
    color: var(--text-500);
    font-size: 14px;
    cursor: pointer;
    transition: background-color 0.2s ease, color 0.2s ease, border-color 0.2s ease;
  }

  .theme-toggle:hover {
    background: var(--pink-soft);
    border-color: var(--pink-border);
    color: var(--pink);
  }

  .panel-body {
    flex: 1;
    display: flex;
    align-items: center;
    padding: 32px 0;
  }

  .form-wrap {
    width: 100%;
    max-width: 380px;
    margin: 0 auto;
  }

  .panel-footer {
    font-size: 12px;
    color: var(--text-300);
  }

  .reveal {
    animation: reveal-up 0.9s var(--ease-out) both;
    animation-delay: calc(0.15s + var(--i) * 70ms);
  }

  @keyframes reveal-up {
    from {
      opacity: 0;
      transform: translateY(18px);
      filter: blur(6px);
    }
    to {
      opacity: 1;
      transform: none;
      filter: none;
    }
  }

  .auth-title {
    font-size: 30px;
    font-weight: 700;
    letter-spacing: -0.6px;
    line-height: 1.2;
    margin-bottom: 10px;
  }

  .auth-subtitle {
    color: var(--text-500);
    margin-bottom: 32px;
    font-size: 15px;
  }

  .form-field {
    margin-bottom: 18px;
  }

  .form-field label {
    display: block;
    font-size: 13px;
    font-weight: 600;
    color: var(--text-800);
    margin-bottom: 6px;
  }

  .field-input {
    width: 100%;
    padding: 14px 15px;
    border: 1px solid var(--border-gray);
    border-radius: 10px;
    font-size: 16px;
    transition: border-color 0.2s ease, box-shadow 0.25s ease;
  }

  .password-rules {
    list-style: none;
    margin: 10px 0 0;
    padding: 0;
    display: grid;
    gap: 5px;
    font-size: 13px;
    color: var(--text-500);
  }

  .password-rules i {
    width: 16px;
    margin-right: 4px;
  }

  .password-rules li.ok {
    color: var(--text-800);
  }

  .password-rules li.ok i {
    color: var(--pink);
  }

  .sr-only {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip-path: inset(50%);
    white-space: nowrap;
  }

  .field-input:focus {
    outline: none;
    border-color: var(--pink);
    box-shadow: 0 0 0 4px rgba(255, 82, 162, 0.16);
  }

  .btn-primary {
    width: 100%;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 10px;
    background: var(--strong-bg);
    color: var(--on-strong);
    border: none;
    padding: 14px 30px;
    border-radius: 10px;
    font-size: 16px;
    font-weight: 600;
    cursor: pointer;
    margin-top: 8px;
    transition: background-color 0.2s ease;
  }

  .btn-primary i {
    font-size: 13px;
    transition: transform 0.35s var(--ease-out);
  }

  .btn-primary:hover:not(:disabled) {
    background: var(--strong-bg-hover);
  }

  .btn-primary:hover:not(:disabled) i {
    transform: translateX(5px);
  }

  .btn-primary:disabled {
    background: var(--strong-bg-disabled);
    cursor: not-allowed;
  }

  .spinner {
    width: 15px;
    height: 15px;
    border-radius: 50%;
    border: 2px solid currentColor;
    border-top-color: transparent;
    animation: spin 0.7s linear infinite;
  }

  @keyframes spin {
    to {
      transform: rotate(360deg);
    }
  }

  .btn-link {
    display: block;
    margin: 22px auto 0;
    background: none;
    border: none;
    text-decoration: underline;
    cursor: pointer;
    color: var(--text-500);
    font-size: 14px;
  }

  .btn-link:hover {
    color: var(--pink);
  }

  .form-error {
    background: var(--pink-soft);
    color: var(--pink-text);
    border: 1px solid var(--pink-border);
    padding: 10px 14px;
    border-radius: 10px;
    font-size: 14px;
    margin-bottom: 20px;
    animation: shake 0.45s ease;
  }

  @keyframes shake {
    20% {
      transform: translateX(-6px);
    }
    40% {
      transform: translateX(5px);
    }
    60% {
      transform: translateX(-3px);
    }
    80% {
      transform: translateX(2px);
    }
  }

  /* ---------- Prawa kolumna: scena z animacją ---------- */

  .stage {
    position: relative;
    display: flex;
    flex-direction: column;
    margin: 12px;
    border-radius: 28px;
    background: #0b0b11;
    color: #fff;
    overflow: hidden;
    isolation: isolate;
    animation: stage-in 1.1s var(--ease-out) both;
    transition: transform 0.9s var(--ease-in-out), opacity 0.6s ease;
  }

  .auth-screen.leaving .stage {
    transform: scale(1.04);
    opacity: 0.6;
  }

  @keyframes stage-in {
    from {
      opacity: 0;
      clip-path: inset(0 0 0 100% round 28px);
    }
    to {
      opacity: 1;
      clip-path: inset(0 round 28px);
    }
  }

  .stage-bg {
    position: absolute;
    inset: 0;
    z-index: -1;
  }

  .orb {
    position: absolute;
    border-radius: 50%;
    filter: blur(90px);
    will-change: transform;
  }

  .orb-1 {
    width: 46%;
    aspect-ratio: 1;
    top: -12%;
    right: -8%;
    background: #ff52a2;
    opacity: 0.55;
    animation: drift-1 19s ease-in-out infinite alternate;
  }

  .orb-2 {
    width: 52%;
    aspect-ratio: 1;
    bottom: -22%;
    left: -12%;
    background: #6d3bff;
    opacity: 0.42;
    animation: drift-2 23s ease-in-out infinite alternate;
  }

  .orb-3 {
    width: 30%;
    aspect-ratio: 1;
    top: 38%;
    left: 44%;
    background: #ff8a5c;
    opacity: 0.22;
    animation: drift-3 17s ease-in-out infinite alternate;
  }

  @keyframes drift-1 {
    to {
      transform: translate(-22%, 26%) scale(1.2);
    }
  }

  @keyframes drift-2 {
    to {
      transform: translate(26%, -20%) scale(0.85);
    }
  }

  @keyframes drift-3 {
    to {
      transform: translate(-40%, -30%) scale(1.35);
    }
  }

  .grid {
    position: absolute;
    inset: 0;
    background-image:
      linear-gradient(rgba(255, 255, 255, 0.06) 1px, transparent 1px),
      linear-gradient(90deg, rgba(255, 255, 255, 0.06) 1px, transparent 1px);
    background-size: 56px 56px;
    mask-image: radial-gradient(ellipse at 50% 45%, #000 0%, transparent 72%);
    -webkit-mask-image: radial-gradient(ellipse at 50% 45%, #000 0%, transparent 72%);
    animation: grid-pan 28s linear infinite;
  }

  @keyframes grid-pan {
    to {
      background-position: 56px 56px;
    }
  }

  .grain {
    position: absolute;
    inset: 0;
    opacity: 0.16;
    mix-blend-mode: overlay;
    background-image: url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='180' height='180'%3E%3Cfilter id='n'%3E%3CfeTurbulence type='fractalNoise' baseFrequency='.9' numOctaves='2' stitchTiles='stitch'/%3E%3C/filter%3E%3Crect width='100%25' height='100%25' filter='url(%23n)'/%3E%3C/svg%3E");
  }

  .comp-area {
    flex: 1;
    min-height: 0;
    display: flex;
    align-items: center;
    justify-content: center;
  }

  .comp-scale {
    flex-shrink: 0;
    width: 680px;
    height: 600px;
  }

  .comp {
    position: relative;
    width: 100%;
    height: 100%;
    transition: transform 0.9s var(--ease-in-out), opacity 0.6s ease, filter 0.6s ease;
  }

  .auth-screen.leaving .comp {
    transform: scale(1.25);
    opacity: 0;
    filter: blur(14px);
  }

  .comp-svg {
    position: absolute;
    inset: 0;
    width: 100%;
    height: 100%;
    overflow: visible;
  }

  .link {
    fill: none;
    stroke: url(#auth-line);
    stroke-width: 1.5;
    stroke-linecap: round;
    stroke-dasharray: 1;
    stroke-dashoffset: 1;
    opacity: 0.7;
    animation: link-draw 1.1s var(--ease-in-out) forwards;
    animation-delay: var(--delay);
  }

  @keyframes link-draw {
    to {
      stroke-dashoffset: 0;
    }
  }

  /* Impuls wędrujący po połączeniu: rozmowa -> asystent -> rezerwacja -> kalendarz -> sprzątanie. */
  .pulse-dot {
    position: absolute;
    top: 0;
    left: 0;
    width: 10px;
    height: 10px;
    border-radius: 50%;
    background: #fff;
    box-shadow: 0 0 0 4px rgba(255, 82, 162, 0.35), 0 0 18px 4px #ff52a2;
    offset-path: var(--path);
    offset-rotate: 0deg;
    opacity: 0;
    animation: travel 10s var(--ease-in-out) infinite;
    animation-delay: calc(2s + var(--delay));
  }

  @keyframes travel {
    0% {
      offset-distance: 0%;
      opacity: 0;
    }
    3% {
      opacity: 1;
    }
    16% {
      opacity: 1;
    }
    19%,
    100% {
      offset-distance: 100%;
      opacity: 0;
    }
  }

  /* Wspólne dla kart sceny: wejście (opacity/scale), unoszenie (transform), paralaksa (translate). */
  .float {
    position: absolute;
    translate: calc(var(--mx) * var(--d) * 1px) calc(var(--my) * var(--d) * 1px);
    transition: translate 0.9s var(--ease-out);
    animation:
      pop-in 1.1s var(--ease-out) both,
      bob var(--fd) ease-in-out infinite;
    animation-delay: var(--delay), var(--delay);
  }

  @keyframes pop-in {
    from {
      opacity: 0;
      scale: 0.82;
      filter: blur(12px);
    }
    to {
      opacity: 1;
      scale: 1;
      filter: blur(0);
    }
  }

  @keyframes bob {
    0%,
    100% {
      transform: translateY(0) rotate(0deg);
    }
    50% {
      transform: translateY(-12px) rotate(0.6deg);
    }
  }

  /* Środkowe kółko stoi w miejscu. */
  .core {
    position: absolute;
    left: 284px;
    top: 244px;
    width: 112px;
    height: 112px;
    animation: pop-in 1.1s var(--ease-out) 0.25s both;
  }

  .core-orb {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    border-radius: 50%;
    overflow: hidden;
    background:
      radial-gradient(circle at 30% 22%, rgba(255, 255, 255, 0.38) 0%, rgba(255, 255, 255, 0) 46%),
      linear-gradient(150deg, rgba(255, 255, 255, 0.2), rgba(255, 255, 255, 0.04));
    border: 1px solid rgba(255, 255, 255, 0.28);
    box-shadow:
      0 0 50px 4px rgba(255, 82, 162, 0.28),
      0 22px 40px -18px rgba(0, 0, 0, 0.7),
      inset 0 1px 0 rgba(255, 255, 255, 0.5),
      inset 0 -10px 22px rgba(255, 82, 162, 0.14);
    backdrop-filter: blur(18px) saturate(160%);
    -webkit-backdrop-filter: blur(18px) saturate(160%);
  }

  .core-logo {
    font-size: 21px;
    font-weight: 700;
    letter-spacing: -0.5px;
    color: #fff;
    text-shadow: 0 2px 10px rgba(0, 0, 0, 0.25);
  }

  .core-logo span {
    color: #ff7ab8;
  }

  .card {
    padding: 18px;
    border-radius: 20px;
    background: linear-gradient(145deg, rgba(255, 255, 255, 0.14), rgba(255, 255, 255, 0.04));
    border: 1px solid rgba(255, 255, 255, 0.14);
    box-shadow:
      0 34px 60px -24px rgba(0, 0, 0, 0.75),
      inset 0 1px 0 rgba(255, 255, 255, 0.18);
    backdrop-filter: blur(22px) saturate(140%);
    -webkit-backdrop-filter: blur(22px) saturate(140%);
  }

  .card strong {
    display: block;
    font-size: 14px;
    font-weight: 600;
    line-height: 1.3;
  }

  .card small {
    display: block;
    font-size: 12px;
    color: rgba(255, 255, 255, 0.6);
  }

  .card-head {
    display: flex;
    align-items: center;
    gap: 12px;
  }

  .card-icon {
    flex-shrink: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    width: 36px;
    height: 36px;
    border-radius: 12px;
    background: rgba(255, 82, 162, 0.22);
    color: #ff8cc0;
    font-size: 14px;
  }

  .card-call {
    left: 0;
    top: 34px;
    width: 264px;
  }

  .live {
    margin-left: auto;
    display: inline-flex;
    align-items: center;
    gap: 5px;
    font-size: 10px;
    font-weight: 700;
    letter-spacing: 0.8px;
    color: #ff8cc0;
  }

  .live span {
    width: 6px;
    height: 6px;
    border-radius: 50%;
    background: #ff52a2;
    animation: blink 1.4s ease-in-out infinite;
  }

  @keyframes blink {
    50% {
      opacity: 0.25;
    }
  }

  .wave {
    display: flex;
    align-items: center;
    gap: 5px;
    height: 44px;
    margin-top: 16px;
  }

  .wave span {
    flex: 1;
    height: 100%;
    border-radius: 99px;
    background: linear-gradient(180deg, #ff9ccb, #ff52a2);
    transform: scaleY(0.2);
    animation: wave 1.25s ease-in-out infinite;
    animation-delay: calc(var(--b) * -0.17s);
  }

  .wave span:nth-child(3n) {
    animation-duration: 0.95s;
  }

  .wave span:nth-child(4n + 1) {
    animation-duration: 1.6s;
    opacity: 0.6;
  }

  @keyframes wave {
    0%,
    100% {
      transform: scaleY(0.18);
    }
    50% {
      transform: scaleY(1);
    }
  }

  .card-booking {
    left: 420px;
    top: 112px;
    width: 260px;
  }

  .check {
    flex-shrink: 0;
    width: 36px;
    height: 36px;
    fill: none;
    stroke: #5ee08a;
    stroke-width: 2.6;
    stroke-linecap: round;
    stroke-linejoin: round;
    filter: drop-shadow(0 0 8px rgba(94, 224, 138, 0.6));
  }

  .check circle,
  .check path {
    stroke-dasharray: 1;
    stroke-dashoffset: 1;
    animation: check-draw 10s var(--ease-in-out) infinite;
    animation-delay: 2s;
  }

  .check circle {
    transform: rotate(-90deg);
    transform-origin: 18px 18px;
  }

  .check path {
    animation-name: check-tick;
  }

  @keyframes check-draw {
    0%,
    34% {
      stroke-dashoffset: 1;
    }
    42%,
    94% {
      stroke-dashoffset: 0;
    }
    100% {
      stroke-dashoffset: 1;
    }
  }

  @keyframes check-tick {
    0%,
    40% {
      stroke-dashoffset: 1;
    }
    47%,
    94% {
      stroke-dashoffset: 0;
    }
    100% {
      stroke-dashoffset: 1;
    }
  }

  .progress {
    height: 5px;
    margin-top: 16px;
    border-radius: 99px;
    background: rgba(255, 255, 255, 0.12);
    overflow: hidden;
  }

  .progress span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: linear-gradient(90deg, #ff52a2, #5ee08a);
    transform-origin: left;
    transform: scaleX(0);
    animation: progress-fill 10s var(--ease-in-out) infinite;
    animation-delay: 2s;
  }

  @keyframes progress-fill {
    0%,
    18% {
      transform: scaleX(0);
    }
    38%,
    94% {
      transform: scaleX(1);
    }
    100% {
      transform: scaleX(0);
    }
  }

  .skeleton-row {
    display: flex;
    gap: 8px;
    margin-top: 12px;
  }

  .skeleton-row span {
    height: 8px;
    border-radius: 99px;
    background: rgba(255, 255, 255, 0.14);
  }

  .skeleton-row span:first-child {
    width: 46%;
  }

  .skeleton-row span:last-child {
    width: 24%;
  }

  .card-calendar {
    left: 18px;
    top: 396px;
    width: 236px;
  }

  .calendar-head {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    margin-bottom: 12px;
  }

  .calendar-grid {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 6px 0;
  }

  .calendar-grid span {
    position: relative;
    height: 20px;
  }

  .calendar-grid span::before {
    content: "";
    position: absolute;
    top: 50%;
    left: 50%;
    width: 6px;
    height: 6px;
    margin: -3px;
    border-radius: 50%;
    background: rgba(255, 255, 255, 0.22);
  }

  .calendar-grid .booked::after {
    content: "";
    position: absolute;
    inset: 0;
    background: linear-gradient(180deg, #ff7ab8, #ff52a2);
    box-shadow: 0 0 14px rgba(255, 82, 162, 0.6);
    opacity: 0;
    animation: cell-on 10s var(--ease-out) infinite;
    animation-delay: calc(2s + var(--k) * 0.16s);
  }

  .calendar-grid .first::after {
    border-radius: 99px 0 0 99px;
  }

  .calendar-grid .last::after {
    border-radius: 0 99px 99px 0;
  }

  @keyframes cell-on {
    0%,
    56% {
      opacity: 0;
      transform: scaleX(0.3);
    }
    61%,
    94% {
      opacity: 1;
      transform: scaleX(1);
    }
    100% {
      opacity: 0;
      transform: scaleX(1);
    }
  }

  .chip-slot {
    left: 430px;
    top: 438px;
  }

  .chip {
    display: inline-flex;
    align-items: center;
    gap: 10px;
    padding: 10px 18px 10px 10px;
    border-radius: 99px;
    font-size: 13px;
    font-weight: 600;
    white-space: nowrap;
    background: linear-gradient(145deg, rgba(94, 224, 138, 0.24), rgba(94, 224, 138, 0.08));
    border: 1px solid rgba(94, 224, 138, 0.4);
    box-shadow: 0 24px 40px -18px rgba(0, 0, 0, 0.7);
    backdrop-filter: blur(18px);
    -webkit-backdrop-filter: blur(18px);
    opacity: 0;
    animation: chip-pop 10s var(--ease-out) infinite;
    animation-delay: 2s;
  }

  .chip-icon {
    display: flex;
    align-items: center;
    justify-content: center;
    width: 28px;
    height: 28px;
    border-radius: 50%;
    background: #5ee08a;
    color: #0b0b11;
    font-size: 12px;
  }

  @keyframes chip-pop {
    0%,
    78% {
      opacity: 0;
      transform: scale(0.8) translateY(10px);
    }
    84%,
    94% {
      opacity: 1;
      transform: none;
    }
    100% {
      opacity: 0;
      transform: scale(0.96);
    }
  }

  .caption {
    padding: 0 clamp(28px, 4vw, 56px) clamp(28px, 4vw, 52px);
    transition: opacity 0.4s ease, transform 0.7s var(--ease-in-out);
  }

  .auth-screen.leaving .caption {
    opacity: 0;
    transform: translateY(24px);
  }

  .eyebrow,
  .line {
    display: block;
    overflow: hidden;
  }

  .eyebrow span,
  .line span {
    display: block;
    animation: line-up 1.1s var(--ease-out) both;
    animation-delay: calc(0.7s + var(--l, 0) * 0.12s);
  }

  .eyebrow span {
    font-size: 11px;
    font-weight: 600;
    letter-spacing: 2.4px;
    text-transform: uppercase;
    color: rgba(255, 255, 255, 0.55);
    animation-delay: 0.55s;
  }

  .caption h2 {
    margin-top: 10px;
    font-size: clamp(30px, 3.4vw, 52px);
    font-weight: 700;
    letter-spacing: -1.4px;
    line-height: 1.08;
  }

  .caption em {
    font-style: normal;
    background: linear-gradient(90deg, #ff52a2, #ffa3cf 50%, #b99bff);
    -webkit-background-clip: text;
    background-clip: text;
    color: transparent;
  }

  @keyframes line-up {
    from {
      transform: translateY(110%);
    }
    to {
      transform: none;
    }
  }

  @media (max-width: 960px) {
    .auth-screen {
      grid-template-columns: 1fr;
    }

    .stage {
      display: none;
    }
  }

  @media (max-width: 640px) {
    .auth-panel {
      padding: 20px 20px 24px;
    }

    .panel-body {
      padding: 24px 0;
    }

    .auth-title {
      font-size: 26px;
    }

    .auth-subtitle {
      margin-bottom: 24px;
    }

    .btn-link {
      padding: 8px 0;
    }

    .panel-footer {
      text-align: center;
    }
  }

  @media (prefers-reduced-motion: reduce) {
    .auth-screen :global(*),
    .auth-screen :global(*::before),
    .auth-screen :global(*::after) {
      animation-duration: 0.01ms !important;
      animation-delay: 0s !important;
      animation-iteration-count: 1 !important;
      transition-duration: 0.01ms !important;
    }

    .pulse-dot {
      display: none;
    }
  }
</style>
