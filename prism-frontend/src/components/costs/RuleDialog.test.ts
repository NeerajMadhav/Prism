import { describe, expect, it } from 'vitest';

import { editableCondition } from '@/components/costs/RuleDialog';
import type { AllocationRule } from '@/types/virtual-tags';

const rule = (conditions: AllocationRule['conditions']): AllocationRule => ({
  id: '1',
  name: 'r',
  tag_key: 'team',
  tag_value: 'Platform',
  priority: 1,
  conditions,
});

describe('editableCondition', () => {
  it('reads a rule made with the form', () => {
    expect(
      editableCondition(rule([{ field: 'service', operator: 'contains', value: 'EC2' }])),
    ).toEqual({ field: 'service', operator: 'contains', value: 'EC2' });
  });

  it('refuses rules the form would damage', () => {
    expect(
      editableCondition(rule([{ field: 'service', operator: 'regex', value: '^E' }])),
    ).toBeNull();
    expect(
      editableCondition(
        rule([
          { field: 'service', operator: 'equals', value: 'a' },
          { field: 'region', operator: 'equals', value: 'b' },
        ]),
      ),
    ).toBeNull();
  });
});
