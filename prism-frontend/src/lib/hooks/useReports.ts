/** PRISM FinOps — monthly report hooks. */

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { toast } from 'sonner';

import * as reportsApi from '@/lib/api/reports';
import type { ReportRef } from '@/lib/api/reports';
import { queryKeys } from '@/lib/query/keys';
import { STALE_TIMES } from '@/lib/query/queryClient';
import { downloadBlob } from '@/lib/utils/download';
import { handleApiError } from '@/lib/utils/errors';
import type { ReportBranding, UpdateBranding, UpdateReportConfig } from '@/types/reports';

export function useReports(orgId: string) {
  return useQuery({
    queryKey: [...queryKeys.reports(orgId), 'config'],
    queryFn: () => reportsApi.get(orgId),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.settings,
  });
}

export function useBranding(orgId: string) {
  return useQuery({
    queryKey: [...queryKeys.reports(orgId), 'branding'],
    queryFn: () => reportsApi.getBranding(orgId),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.settings,
  });
}

export function useUpdateBranding(orgId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateBranding) => reportsApi.updateBranding(orgId, body),
    onSuccess: () => {
      // The brand is part of every report, so the open one is fetched again too.
      void queryClient.invalidateQueries({ queryKey: queryKeys.reports(orgId) });
      toast.success('Report branding saved');
    },
    onError: (error) => handleApiError(error),
  });
}

export function useReportArchive(orgId: string) {
  return useQuery({
    queryKey: [...queryKeys.reports(orgId), 'archive'],
    queryFn: () => reportsApi.listArchive(orgId),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.accounts,
  });
}

export function useReportHtml(orgId: string, ref: ReportRef) {
  return useQuery({
    queryKey: [...queryKeys.reports(orgId), 'html', ref],
    queryFn: () => reportsApi.getHtml(orgId, ref),
    enabled: Boolean(orgId),
    staleTime: STALE_TIMES.costs,
  });
}

export function useUpdateReports(orgId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (body: UpdateReportConfig) => reportsApi.update(orgId, body),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.reports(orgId) });
      toast.success('Report schedule saved');
    },
    onError: (error) => handleApiError(error),
  });
}

export function useGenerateReport(orgId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (month: string) => reportsApi.generate(orgId, month),
    onSuccess: () => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.reports(orgId) });
      toast.success('Report created');
    },
    onError: (error) => handleApiError(error),
  });
}

export function useSendReport(orgId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ month, recipients }: { month: string; recipients: string[] }) =>
      reportsApi.send(orgId, month, recipients),
    onSuccess: (data) => {
      void queryClient.invalidateQueries({ queryKey: queryKeys.reports(orgId) });
      toast.success(data.message);
    },
    onError: (error) => handleApiError(error),
  });
}

/** `Acme Corp`, `2026-11` → `acme-corp-cloud-costs-2026-11`. */
export function reportFileName(company: string | undefined, month: string): string {
  const slug = (company ?? '')
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, '-')
    .replace(/^-|-$/g, '');
  return [slug, 'cloud-costs', month].filter(Boolean).join('-');
}

/** Saves the report to the user's computer as an HTML page or a PDF. */
export function useDownloadReport(orgId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: async ({ ref, format }: { ref: ReportRef; format: 'html' | 'pdf' }) => {
      const blob =
        format === 'pdf'
          ? await reportsApi.getPdf(orgId, ref)
          : new Blob([await reportsApi.getHtml(orgId, ref)], { type: 'text/html;charset=utf-8' });
      const brand = queryClient.getQueryData<ReportBranding>([
        ...queryKeys.reports(orgId),
        'branding',
      ]);
      downloadBlob(blob, `${reportFileName(brand?.company_name, ref.month)}.${format}`);
    },
    onError: (error) => handleApiError(error),
  });
}
