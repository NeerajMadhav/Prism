/** PRISM FinOps — allocation rule types (the API calls them virtual tags). */

export type RuleField = 'service' | 'account_id' | 'provider' | 'region';
export type RuleOperator = 'contains' | 'equals' | 'starts_with';

export interface RuleCondition {
  field: RuleField;
  operator: RuleOperator;
  value: string;
}

export interface AllocationRuleInput {
  name: string;
  tag_key: string;
  tag_value: string;
  conditions: RuleCondition[];
}

export interface AllocationRule extends Omit<AllocationRuleInput, 'conditions'> {
  id: string;
  /** Lower runs first; the first matching rule for a tag wins. */
  priority: number;
  // Rules created through the API can use fields and operators this form does not offer.
  conditions: { field?: string; operator?: string; op?: string; value?: string }[];
}
