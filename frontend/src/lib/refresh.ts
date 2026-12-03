/**
 * How often screens reload their data, in one place. Pick by how fast the data changes, not per page:
 *
 * - LIVE: things happening right now (running calls, a call in progress, a dialling campaign).
 * - ACTIVE: lists that grow while you watch (call logs, dashboards, sign-ins).
 * - LIST: data that changes when someone edits it (organizations, users, settings, audit).
 *
 * Every query also reloads when the tab becomes visible again (see providers.tsx), and polling pauses while the
 * tab is in the background.
 */
export const REFRESH = {
  LIVE: 5_000,
  ACTIVE: 15_000,
  LIST: 60_000,
} as const;

/** LIVE while any item is still live, otherwise ACTIVE. For lists that may hold running calls or campaigns. */
export function liveWhile<T>(isLive: (item: T) => boolean) {
  return (query: { state: { data?: T[] } }) => (query.state.data?.some(isLive) ? REFRESH.LIVE : REFRESH.ACTIVE);
}
