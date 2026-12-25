/** PRISM FinOps — one place for a query's loading, error and empty states. */

import type { UseQueryResult } from '@tanstack/react-query';
import type { ReactNode } from 'react';

import { ErrorState } from '@/components/common/ErrorState';
import { LoadingSkeleton, type LoadingSkeletonVariant } from '@/components/common/LoadingSkeleton';

interface QueryViewProps<T> {
  query: UseQueryResult<T>;
  skeleton?: LoadingSkeletonVariant;
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
  children: (data: T) => ReactNode;
}

export function QueryView<T>({ query, skeleton, isEmpty, empty, children }: QueryViewProps<T>) {
  // Data already on screen stays there when a background refresh fails.
  if (query.data !== undefined) {
    return isEmpty?.(query.data) ? empty : children(query.data);
  }
  if (query.isError) {
    return <ErrorState error={query.error} retry={() => void query.refetch()} />;
  }
  return <LoadingSkeleton variant={skeleton} />;
}
