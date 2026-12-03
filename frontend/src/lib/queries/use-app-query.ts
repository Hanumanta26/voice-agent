"use client";

import { useQuery, type DefaultError, type QueryKey, type UseQueryOptions, type UseQueryResult } from "@tanstack/react-query";
import { useSyncExternalStore } from "react";

const noop = () => () => {};

/**
 * False while React hydrates server HTML (and on the server), true afterwards. During hydration React uses the
 * server snapshot, so every component hydrates with the same value the server rendered with.
 */
export function useHydrated(): boolean {
  return useSyncExternalStore(
    noop,
    () => true,
    () => false,
  );
}

/**
 * useQuery for every hook in lib/queries. Pages are rendered on the server without data. If the browser already has
 * the data in its cache when a page hydrates (the app shell fetched /me, or another screen loaded the same query),
 * rendering it at once would differ from the server HTML and React throws the tree away ("hydration failed").
 * So during hydration this reports exactly what the server saw (no data yet), and the real result one render later.
 */
export function useAppQuery<TData = unknown, TKey extends QueryKey = QueryKey>(
  options: UseQueryOptions<TData, DefaultError, TData, TKey>,
): UseQueryResult<TData, DefaultError> {
  const result = useQuery(options);
  const hydrated = useHydrated();
  if (hydrated) return result;
  return {
    ...result,
    data: undefined,
    error: null,
    status: "pending",
    fetchStatus: "idle",
    isPending: true,
    isLoading: false,
    isFetching: false,
    isSuccess: false,
    isError: false,
    isLoadingError: false,
    isRefetchError: false,
    isPlaceholderData: false,
  } as UseQueryResult<TData, DefaultError>;
}
