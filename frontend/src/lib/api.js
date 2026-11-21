// Backend base URL. Pusty string = wywołania względne (lokalny dev, proxy w vite.config.js).
// Na Cloudflare ustaw zmienną budowania VITE_API_URL na publiczny adres backendu (Render).
export const API_BASE = import.meta.env.VITE_API_URL ?? "";

// Żądania, dla których 401 oznacza zwykły błąd (zły login, brak sesji przy starcie), a nie utratę sesji.
const SESSION_NEUTRAL_PATHS = ["/api/auth/login", "/api/auth/register", "/api/auth/logout", "/api/auth/me", "/api/demo/me"];

const CSRF_HEADER = "X-CSRF-Token";
const UNSAFE_METHODS = new Set(["POST", "PUT", "PATCH", "DELETE"]);

// Token CSRF żyje tylko w pamięci karty: backend odsyła go w nagłówku każdej odpowiedzi
// dla zalogowanego użytkownika (po odświeżeniu strony przychodzi z GET /api/auth/me).
let csrfToken = null;
let onSessionExpired = null;

function urlOf(input) {
  return typeof input === "string" ? input : (input?.url ?? String(input));
}

// Owijamy fetch raz, żeby nie wpisywać obsługi tokena CSRF i wygasłej sesji w każdej stronie z osobna.
// Wywoływane w main.js przed zamontowaniem aplikacji.
export function installApiFetch() {
  const originalFetch = window.fetch.bind(window);

  window.fetch = async (input, init) => {
    const url = urlOf(input);
    // Tylko nasze API - token nie może wyciec do zewnętrznych usług (np. wyszukiwarki adresów).
    const isApiCall = url.startsWith(`${API_BASE}/api/`);
    if (!isApiCall) return originalFetch(input, init);

    const method = (init?.method ?? "GET").toUpperCase();
    if (csrfToken && UNSAFE_METHODS.has(method)) {
      const headers = new Headers(init?.headers);
      headers.set(CSRF_HEADER, csrfToken);
      init = { ...init, headers };
    }

    const response = await originalFetch(input, init);

    const freshToken = response.headers.get(CSRF_HEADER);
    if (freshToken) csrfToken = freshToken;

    // 401 na zwykłe żądanie = sesja wygasła (lub została unieważniona, np. po zmianie hasła z innego urządzenia).
    if (response.status === 401) {
      const isNeutral = SESSION_NEUTRAL_PATHS.some((path) => url.startsWith(`${API_BASE}${path}`));
      if (!isNeutral) {
        csrfToken = null;
        onSessionExpired?.();
      }
    }
    return response;
  };
}

export function watchSessionExpiry(onExpired) {
  onSessionExpired = onExpired;
}
