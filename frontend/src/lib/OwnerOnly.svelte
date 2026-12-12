<script>
  import { useAccess } from "./access.js";

  // Element do edycji: właściciel widzi go bez zmian, konto tylko do odczytu - pod nakładką i nieaktywny.
  // `panel` = cały formularz z widocznym komunikatem; bez niego (przyciski) komunikat pokazuje się w dymku.
  let { children, panel = false, full = false } = $props();

  const MESSAGE = "Tylko właściciel ma prawo modyfikowania tych wartości";
  const access = useAccess();

  let overlayEl = $state();
  let bubbleEl = $state();
  let open = $state(false);

  function show() {
    if (open || !bubbleEl) return;
    // Popover leży w warstwie nad stroną, więc nie ucina go żaden kontener z przewijaniem.
    bubbleEl.showPopover();
    open = true;
    const anchor = overlayEl.getBoundingClientRect();
    const bubble = bubbleEl.getBoundingClientRect();
    const left = anchor.left + anchor.width / 2 - bubble.width / 2;
    const above = anchor.top - bubble.height - 8;
    bubbleEl.style.left = `${Math.max(12, Math.min(left, window.innerWidth - bubble.width - 12))}px`;
    bubbleEl.style.top = `${above >= 8 ? above : anchor.bottom + 8}px`;
  }

  function hide() {
    if (!open) return;
    open = false;
    if (bubbleEl?.matches(":popover-open")) bubbleEl.hidePopover();
  }

  $effect(() => {
    if (!open) return;
    const onPointerDown = (event) => {
      if (!overlayEl?.contains(event.target)) hide();
    };
    const onKeydown = (event) => {
      if (event.key === "Escape") hide();
    };
    window.addEventListener("scroll", hide, true);
    window.addEventListener("pointerdown", onPointerDown);
    window.addEventListener("keydown", onKeydown);
    return () => {
      window.removeEventListener("scroll", hide, true);
      window.removeEventListener("pointerdown", onPointerDown);
      window.removeEventListener("keydown", onKeydown);
    };
  });
</script>

{#if !access.readOnly}
  {@render children()}
{:else if panel}
  <div class="owner-panel">
    <div class="owner-panel-content" inert>{@render children()}</div>
    <div class="owner-panel-overlay">
      <p><i class="fa-solid fa-lock" aria-hidden="true"></i> {MESSAGE}</p>
    </div>
  </div>
{:else}
  <span class="owner-action" class:full>
    <span class="owner-action-content" inert>{@render children()}</span>
    <button
      type="button"
      class="owner-action-overlay"
      aria-label={MESSAGE}
      bind:this={overlayEl}
      onpointerenter={(event) => event.pointerType === "mouse" && show()}
      onpointerleave={(event) => event.pointerType === "mouse" && hide()}
      onfocus={show}
      onblur={hide}
      onclick={show}
    >
      <i class="fa-solid fa-lock" aria-hidden="true"></i>
    </button>
    <span class="owner-bubble" popover="manual" role="tooltip" bind:this={bubbleEl}>{MESSAGE}</span>
  </span>
{/if}

<style>
  .owner-panel {
    position: relative;
  }

  .owner-panel-overlay {
    position: absolute;
    inset: 0;
    display: flex;
    align-items: flex-end;
    border-radius: 12px;
    cursor: not-allowed;
    /* Wartości mają zostać czytelne - zasłaniamy dopiero dół formularza z przyciskami zapisu. */
    background: linear-gradient(to top, var(--surface) 56px, transparent 130px);
  }

  .owner-panel-overlay p {
    flex: 1;
    margin: 12px;
    padding: 10px 14px;
    border: 1px solid var(--pink-border);
    border-radius: 8px;
    background: var(--pink-soft);
    color: var(--pink-text);
    font-size: 13px;
    font-weight: 600;
    line-height: 1.4;
  }

  .owner-panel-overlay i {
    margin-right: 6px;
  }

  .owner-action {
    position: relative;
    display: inline-flex;
    flex-shrink: 0;
  }

  .owner-action.full {
    display: flex;
    width: 100%;
  }

  .owner-action-content {
    display: inline-flex;
    align-items: center;
    gap: 8px;
    opacity: 0.45;
  }

  .full .owner-action-content {
    display: flex;
    flex-direction: column;
    align-items: stretch;
    width: 100%;
  }

  .owner-action-overlay {
    position: absolute;
    inset: 0;
    padding: 0;
    border: none;
    border-radius: 6px;
    background: transparent;
    cursor: not-allowed;
  }

  .owner-action-overlay:focus-visible {
    outline: 2px solid var(--pink);
    outline-offset: 2px;
  }

  .owner-action-overlay i {
    position: absolute;
    top: -7px;
    right: -7px;
    width: 20px;
    height: 20px;
    display: flex;
    align-items: center;
    justify-content: center;
    border: 1px solid var(--pink-border);
    border-radius: 50%;
    background: var(--pink-soft);
    color: var(--pink-text);
    font-size: 9px;
  }

  .owner-bubble {
    position: fixed;
    inset: auto;
    margin: 0;
    max-width: min(280px, calc(100vw - 24px));
    padding: 9px 13px;
    border: none;
    border-radius: 8px;
    background: var(--strong-bg);
    color: var(--on-strong);
    font-size: 13px;
    font-weight: 600;
    line-height: 1.4;
    text-align: center;
    pointer-events: none;
  }
</style>
