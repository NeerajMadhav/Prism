/** PRISM FinOps — UI preferences store with persistence. */

import { create } from 'zustand';
import { persist } from 'zustand/middleware';

import { currentMonth } from '@/lib/utils/dates';
import type { CostView } from '@/types/costs';

export type DateRangePreset = '7d' | '30d' | 'month';
export type PageSize = 20 | 50 | 100;

interface UiState {
  sidebarCollapsed: boolean;
  commandPaletteOpen: boolean;
  costView: CostView;
  defaultDateRangePreset: DateRangePreset;
  pageSize: PageSize;
  /** Month chosen in Costs, shared by its tabs. Null means the current one, so it rolls over. */
  month: string | null;
  toggleSidebar: () => void;
  openCommandPalette: () => void;
  closeCommandPalette: () => void;
  setCostView: (view: CostView) => void;
  setDatePreset: (preset: DateRangePreset) => void;
  setPageSize: (size: PageSize) => void;
  setMonth: (month: string) => void;
}

/** Persisted UI preferences (sidebar, filters, table page size). */
export const useUiStore = create<UiState>()(
  persist(
    (set, get) => ({
      sidebarCollapsed: false,
      commandPaletteOpen: false,
      costView: 'unblended',
      defaultDateRangePreset: 'month',
      pageSize: 20,
      month: null,
      toggleSidebar: () =>
        set({ sidebarCollapsed: !get().sidebarCollapsed }),
      openCommandPalette: () => set({ commandPaletteOpen: true }),
      closeCommandPalette: () => set({ commandPaletteOpen: false }),
      setCostView: (view) => set({ costView: view }),
      setDatePreset: (preset) => set({ defaultDateRangePreset: preset }),
      setPageSize: (size) => set({ pageSize: size }),
      setMonth: (month) => set({ month: month === currentMonth() ? null : month }),
    }),
    {
      name: 'prism-ui',
      partialize: (state) => ({
        sidebarCollapsed: state.sidebarCollapsed,
        costView: state.costView,
        defaultDateRangePreset: state.defaultDateRangePreset,
        pageSize: state.pageSize,
      }),
    },
  ),
);

/** The month every Costs tab shows, so switching tabs does not reset it. */
export function useMonth(): [string, (month: string) => void] {
  const month = useUiStore((state) => state.month) ?? currentMonth();
  return [month, useUiStore((state) => state.setMonth)];
}
