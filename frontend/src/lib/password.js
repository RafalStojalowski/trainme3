// Wymagania silnego hasła przy zakładaniu konta. Zwraca listę do pokazania pod polem hasła.
const MIN_LENGTH = 12;
// Krótsze fragmenty (np. "jan") trafiają się w hasłach przypadkiem.
const MIN_PERSONAL_LENGTH = 4;

export function passwordRules(password, { email = "", fullName = "" } = {}) {
  const lower = password.toLowerCase();
  const personal = [email.split("@")[0], ...fullName.split(/\s+/)]
    .map((part) => part.trim().toLowerCase())
    .filter((part) => part.length >= MIN_PERSONAL_LENGTH);

  return [
    { key: "length", label: `Co najmniej ${MIN_LENGTH} znaków`, ok: [...password].length >= MIN_LENGTH },
    { key: "case", label: "Mała i wielka litera", ok: /\p{Ll}/u.test(password) && /\p{Lu}/u.test(password) },
    { key: "digit", label: "Cyfra", ok: /\d/.test(password) },
    { key: "special", label: "Znak specjalny, np. ! ? # %", ok: /[^\p{L}\p{N}\s]/u.test(password) },
    {
      key: "personal",
      label: "Bez imienia, nazwiska i adresu e-mail",
      ok: password.length > 0 && !personal.some((part) => lower.includes(part)),
    },
  ];
}

// Znaki łatwe do pomylenia przy przepisywaniu (0/O, 1/l/I) są pominięte.
const GENERATED_CHARS = "abcdefghijkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789!?#%+=";
const GENERATED_LENGTH = 16;

// Losowe hasło spełniające wszystkie wymagania z passwordRules.
export function generatePassword(personal) {
  for (;;) {
    const values = crypto.getRandomValues(new Uint32Array(GENERATED_LENGTH));
    const password = Array.from(values, (value) => GENERATED_CHARS[value % GENERATED_CHARS.length]).join("");
    if (passwordRules(password, personal).every((rule) => rule.ok)) return password;
  }
}
