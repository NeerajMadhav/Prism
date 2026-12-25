/** PRISM FinOps — how well cloud cost is managed, measure by measure. */

'use client';

import { AlertTriangle, CheckCircle2, OctagonAlert } from 'lucide-react';

import { DataCard } from '@/components/common/DataCard';
import { PageHeader } from '@/components/common/PageHeader';
import { Panel } from '@/components/common/Panel';
import { QueryView } from '@/components/common/QueryView';
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from '@/components/ui/table';
import { useOrg } from '@/lib/hooks/useOrg';
import { useScorecard } from '@/lib/hooks/useScorecard';
import { cn } from '@/lib/utils';

const STATUS = {
  green: { label: 'On target', icon: CheckCircle2, className: 'text-success' },
  yellow: { label: 'Close', icon: AlertTriangle, className: 'text-warning' },
  red: { label: 'Needs work', icon: OctagonAlert, className: 'text-danger' },
};
const MEASURES: Record<string, { label: string; unit: '%' | ' h' }> = {
  tagging_coverage: { label: 'Spend that is tagged', unit: '%' },
  idle_resource_rate: { label: 'Resources in use', unit: '%' },
  commitment_coverage: { label: 'Spend covered by commitments', unit: '%' },
  budget_cap_coverage: { label: 'Spend covered by budgets', unit: '%' },
  forecast_accuracy: { label: 'Forecast accuracy', unit: '%' },
  alert_response_time: { label: 'Time to acknowledge alerts', unit: ' h' },
  recommendation_action_rate: { label: 'Recommendations acted on', unit: '%' },
};

export default function ScorecardPage() {
  const orgId = useOrg()?.id ?? '';
  const scorecard = useScorecard(orgId);

  return (
    <>
      <PageHeader
        title="Scorecard"
        description="How well your cloud cost is managed this month, and what to improve first."
      />
      <QueryView query={scorecard} skeleton="kpi-row">
        {(data) => (
          <div className="space-y-6">
            <DataCard
              title="Overall"
              value={`${data.grade} · ${Math.round(data.overall_score)} of 100`}
              className="sm:max-w-xs"
            />
            <Panel flush>
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead className="pl-5">Measure</TableHead>
                    <TableHead className="text-right">Now</TableHead>
                    <TableHead className="hidden text-right sm:table-cell">Target</TableHead>
                    <TableHead className="pr-2 sm:pr-5">State</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {data.metrics.map((metric) => {
                    const measure = MEASURES[metric.name];
                    const status = STATUS[metric.status];
                    return (
                      <TableRow key={metric.name}>
                        <TableCell className="pl-5 font-medium whitespace-normal">
                          {measure?.label ?? metric.name.replaceAll('_', ' ')}
                          <span className="block text-xs font-normal text-muted-foreground sm:hidden">
                            Target {metric.target_value}
                            {measure?.unit}
                          </span>
                        </TableCell>
                        <TableCell className="text-right tabular-nums">
                          {metric.current_value}
                          {measure?.unit}
                        </TableCell>
                        <TableCell className="hidden text-right tabular-nums sm:table-cell">
                          {metric.target_value}
                          {measure?.unit}
                        </TableCell>
                        <TableCell className="pr-2 sm:pr-5">
                          <span
                            className={cn(
                              'inline-flex items-center gap-1.5 font-medium',
                              status.className,
                            )}
                          >
                            <status.icon className="size-4" aria-hidden />
                            {status.label}
                          </span>
                        </TableCell>
                      </TableRow>
                    );
                  })}
                </TableBody>
              </Table>
            </Panel>
          </div>
        )}
      </QueryView>
    </>
  );
}
