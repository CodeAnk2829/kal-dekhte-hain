const DAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
  "November", "December"];

/** A date without a time would be read as London time, so midnight here is added. */
const read = (when: string) => new Date(when.includes("T") ? when : `${when}T00:00:00`);

export const weekday = (when: string) => DAYS[read(when).getDay()]!;
export const month = (when: string) => MONTHS[read(when).getMonth()]!;
export const dayOfMonth = (when: string) => read(when).getDate();

/** Mon 4 Jan */
export const day = (when: string) => `${weekday(when).slice(0, 3)} ${dayOfMonth(when)} ${month(when).slice(0, 3)}`;

/** Mon 4 January 2027 */
export const longDay = (when: string) =>
  `${weekday(when).slice(0, 3)} ${dayOfMonth(when)} ${month(when)} ${read(when).getFullYear()}`;

/** 7:00 pm */
export function clock(when: string): string {
  const at = read(when);
  const minutes = String(at.getMinutes()).padStart(2, "0");
  return `${at.getHours() % 12 || 12}:${minutes} ${at.getHours() < 12 ? "am" : "pm"}`;
}

export const rupees = (amount: number) => `₹${amount.toFixed(2)}`;
export const count = (n: number, thing: string) => `${n} ${thing}${n === 1 ? "" : "s"}`;

/** The colour class for a category. */
export const tone = (genre: string) => `tone-${genre.toLowerCase().replace(/[^a-z]+/g, "-")}`;
