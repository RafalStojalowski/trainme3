import { API_BASE } from "./api.js";
import { formatDate } from "./format.js";

// Typ lokali konta (z GET /api/workspace -> venue). Domyślnie noclegi - tak działały konta przed konfiguratorem.
export const DEFAULT_VENUE = {
  type: "accommodation",
  unit: "night",
  resource_singular: "pokój",
  resource_plural: "pokoje",
  hours_label: "Godziny pracy recepcji",
  uses_party_size: true,
  uses_services: false,
  resource_has_price: true,
  // false = noclegi bez pokoi: rezerwuje się cały lokal (jeden zasób „Cały lokal” na lokal).
  use_rooms: true,
};

export function capitalize(text) {
  return text ? text.charAt(0).toUpperCase() + text.slice(1) : "";
}

// "2026-11-30T18:00:00" -> "18:00" (czas lokalny lokalu, bez strefy).
export function timeOf(isoDateTime) {
  return String(isoDateTime ?? "").slice(11, 16);
}

export function nightsBetween(startIso, endIso) {
  const start = new Date(`${startIso}T00:00:00`);
  const end = new Date(`${endIso}T00:00:00`);
  return Math.max(0, Math.round((end - start) / 86400000));
}

// Kiedy: noclegi - "30.11.2026 – 02.12.2026", godziny - "30.11.2026, 18:00–20:00".
export function bookingWhen(booking, venue) {
  if (venue.unit === "night") return `${formatDate(booking.check_in)} – ${formatDate(booking.check_out)}`;
  return `${formatDate(booking.check_in)}, ${timeOf(booking.start_at)}–${timeOf(booking.end_at)}`;
}

// Krótki dopisek na kartę rezerwacji: liczba nocy, liczba osób albo usługa.
export function bookingTag(booking, venue) {
  if (venue.unit === "night") return `${nightsBetween(booking.check_in, booking.check_out)} noc(e)`;
  if (booking.offering_name) return booking.offering_name;
  if (booking.party_size) return `${booking.party_size} os.`;
  return `${timeOf(booking.start_at)}–${timeOf(booking.end_at)}`;
}

export function emptyBookingForm(resources, todayIso) {
  return {
    resource_id: resources.find((r) => r.is_active)?.id ?? resources[0]?.id ?? "",
    guest_name: "",
    guest_phone: "",
    check_in: todayIso,
    check_out: "",
    date: todayIso,
    time: "",
    party_size: 2,
    offering_id: "",
  };
}

export function bookingToForm(booking) {
  return {
    resource_id: booking.resource_id,
    guest_name: booking.guest_name,
    guest_phone: booking.guest_phone ?? "",
    check_in: booking.check_in,
    check_out: booking.check_out,
    date: booking.check_in,
    time: timeOf(booking.start_at),
    party_size: booking.party_size ?? 2,
    offering_id: booking.offering_id ?? "",
  };
}

// Komunikat walidacji po polsku albo "" - te same warunki co w backendzie.
export function bookingFormError(form, venue) {
  if (!String(form.guest_name).trim()) return "Podaj imię i nazwisko.";
  if (!form.resource_id) return `Wybierz: ${venue.resource_singular}.`;
  if (venue.unit === "night") {
    if (!form.check_in || !form.check_out) return "Podaj datę przyjazdu i wyjazdu.";
    if (form.check_out <= form.check_in) return "Data wyjazdu musi być późniejsza niż data przyjazdu.";
    return "";
  }
  if (!form.date || !/^\d{2}:\d{2}$/.test(form.time)) return "Podaj datę i godzinę.";
  if (venue.uses_party_size) {
    const people = Number(form.party_size);
    if (!Number.isInteger(people) || people < 1 || people > 50) return "Liczba osób musi wynosić od 1 do 50.";
  }
  if (venue.uses_services && !form.offering_id) return "Wybierz usługę.";
  return "";
}

export function bookingPayload(form, venue, guestPhone) {
  const common = {
    resource_id: Number(form.resource_id),
    guest_name: String(form.guest_name).trim(),
    guest_phone: guestPhone,
  };
  if (venue.unit === "night") {
    return { kind: "night", ...common, check_in: form.check_in, check_out: form.check_out };
  }
  return {
    kind: "slot",
    ...common,
    start_at: `${form.date}T${form.time}`,
    party_size: venue.uses_party_size ? Number(form.party_size) : null,
    offering_id: venue.uses_services && form.offering_id ? Number(form.offering_id) : null,
  };
}

// Usługi wszystkich lokali, w których są podane zasoby: { [location_id]: [usługa, ...] }.
export async function loadOfferingsByLocation(resources) {
  const locationIds = [...new Set(resources.map((r) => r.location_id))];
  const entries = await Promise.all(
    locationIds.map(async (id) => {
      const res = await fetch(`${API_BASE}/api/locations/${id}/offerings`, { credentials: "include" });
      if (!res.ok) throw new Error(String(res.status));
      return [id, await res.json()];
    }),
  );
  return Object.fromEntries(entries);
}
