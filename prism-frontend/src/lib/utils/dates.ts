/** PRISM FinOps — timezone-aware date formatting. */

import { formatDistanceToNow } from 'date-fns';
import { formatInTimeZone, fromZonedTime, toZonedTime } from 'date-fns-tz';

/** Formats an ISO timestamp in the organization's timezone. */
export function formatDate(
  isoString: string,
  tz: string,
  fmt = 'MMM d, yyyy',
): string {
  return formatInTimeZone(isoString, tz, fmt);
}

/** Returns a human-readable relative time string. */
export function formatRelative(isoString: string): string {
  return formatDistanceToNow(new Date(isoString), { addSuffix: true });
}

/** Date and time in the reader's own timezone. */
export function formatDateTime(isoString: string): string {
  return new Date(isoString).toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

/** Converts a date into the organization's timezone. */
export function toOrgTz(date: Date, tz: string): Date {
  return toZonedTime(date, tz);
}

/** Returns the current time in the organization's timezone. */
export function getOrgNow(tz: string): Date {
  return toZonedTime(new Date(), tz);
}

/** Formats a date as an API date parameter (YYYY-MM-DD). */
export function formatDateForApi(date: Date): string {
  return formatInTimeZone(date, 'UTC', 'yyyy-MM-dd');
}

/** Formats a datetime as an ISO string for API datetime fields. */
export function formatDateTimeForApi(date: Date): string {
  return fromZonedTime(date, 'UTC').toISOString();
}

/** Current UTC month as `YYYY-MM`; billing days are UTC days. */
export function currentMonth(): string {
  return new Date().toISOString().slice(0, 7);
}

/** Moves a `YYYY-MM` month by a number of months. */
export function shiftMonth(month: string, by: number): string {
  const [year, m] = month.split('-').map(Number);
  return new Date(Date.UTC(year, m - 1 + by, 1)).toISOString().slice(0, 7);
}

/** `2026-11` → `November 2026`. */
export function formatMonth(month: string): string {
  return formatDate(`${month}-01T00:00:00Z`, 'UTC', 'MMMM yyyy');
}

/** Formats a calendar day (`YYYY-MM-DD`) without shifting it to the viewer's timezone. */
export function formatDay(day: string, fmt = 'MMM d'): string {
  return formatDate(`${day}T00:00:00Z`, 'UTC', fmt);
}
