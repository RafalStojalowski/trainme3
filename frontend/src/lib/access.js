import { getContext, setContext } from "svelte";

const KEY = Symbol("access");

// Uprawnienia konta dla stron i komponentów pod App.svelte. To tylko wygląd - zmian pilnuje backend (403).
export function provideAccess(isReadOnly) {
  setContext(KEY, {
    get readOnly() {
      return isReadOnly();
    },
  });
}

export function useAccess() {
  return getContext(KEY) ?? { readOnly: false };
}
