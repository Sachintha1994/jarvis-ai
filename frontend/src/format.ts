// Every time is shown in the owner's timezone, wherever the browser is.
let timezone = "Asia/Colombo";

export function setTimezone(value: string) {
  timezone = value;
}

function format(value: Date, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: timezone, ...options }).format(value);
}

function dayKey(value: Date): string {
  return format(value, { year: "numeric", month: "2-digit", day: "2-digit" });
}

export function time(value: string): string {
  return format(new Date(value), { hour: "2-digit", minute: "2-digit" });
}

/** "14:05" today, "Yesterday", or "18 Dec". */
export function shortDate(value: string): string {
  const moment = new Date(value);
  const now = new Date();
  if (dayKey(moment) === dayKey(now)) return time(value);
  if (dayKey(moment) === dayKey(new Date(now.getTime() - 86_400_000))) return "Yesterday";
  return format(moment, { day: "numeric", month: "short" });
}

/** "Today", "Yesterday", or "Friday 18 December": the heading above a day's mail. */
export function dayOf(value: string): string {
  const moment = new Date(value);
  const now = new Date();
  if (dayKey(moment) === dayKey(now)) return "Today";
  if (dayKey(moment) === dayKey(new Date(now.getTime() - 86_400_000))) return "Yesterday";
  return format(moment, { weekday: "long", day: "numeric", month: "long" });
}

export function fullDate(value: string): string {
  const moment = new Date(value);
  return `${format(moment, { weekday: "long", day: "numeric", month: "long", year: "numeric" })}, ${time(value)}`;
}

export function today(): string {
  return format(new Date(), { weekday: "long", day: "numeric", month: "long" });
}

/** Deadlines without a time are stored as 23:59. */
export function deadline(value: string): string {
  const moment = new Date(value);
  const now = new Date();
  const tomorrow = new Date(now.getTime() + 86_400_000);
  const day =
    dayKey(moment) === dayKey(now)
      ? "Today"
      : dayKey(moment) === dayKey(tomorrow)
        ? "Tomorrow"
        : format(moment, { weekday: "short", day: "numeric", month: "short" });
  return time(value) === "23:59" ? day : `${day}, ${time(value)}`;
}

/** A calendar day such as "2026-12-22", which has no timezone. */
export function weekday(day: string, style: "short" | "long"): string {
  const options: Intl.DateTimeFormatOptions =
    style === "short" ? { weekday: "short" } : { weekday: "long", day: "numeric", month: "long" };
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options }).format(new Date(day));
}

export function ago(value: string): string {
  const minutes = Math.round((Date.now() - new Date(value).getTime()) / 60_000);
  if (minutes < 1) return "just now";
  if (minutes < 60) return `${minutes} min ago`;
  if (minutes < 1440) return `${Math.round(minutes / 60)} h ago`;
  return shortDate(value);
}

export function plural(count: number, one: string, many = `${one}s`): string {
  return `${count.toLocaleString("en")} ${count === 1 ? one : many}`;
}

/** For date and time fields, which hold the owner's clock without an offset. */
export function fieldValues(value: string | null): { date: string; time: string } {
  if (!value) return { date: "", time: "" };
  const parts = new Intl.DateTimeFormat("sv-SE", {
    timeZone: timezone,
    dateStyle: "short",
    timeStyle: "short",
  }).format(new Date(value));
  const [date = "", clock = ""] = parts.split(" ");
  return { date, time: clock };
}
