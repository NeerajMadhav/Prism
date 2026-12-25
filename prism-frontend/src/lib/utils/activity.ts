/** PRISM FinOps — audit log actions in plain words. The codes come from the backend. */

const ACTIONS: Record<string, string> = {
  'account.connected': 'added the connection',
  'account.removed': 'deleted the connection',
  'account.updated': 'changed the connection',
  'allocation.created': 'added the allocation rule',
  'allocation.deleted': 'removed the allocation rule',
  'allocation.updated': 'changed the allocation rule',
  'api_key.created': 'created the API key',
  'api_key.revoked': 'deleted the API key',
  'assistant.removed': 'removed the AI model',
  'assistant.updated': 'changed the AI model',
  'budget.created': 'created the budget',
  'budget.deleted': 'deleted the budget',
  'budget.updated': 'changed the budget',
  'invite.resent': 'sent a new invite to',
  'invite.revoked': 'withdrew the invite for',
  'invite.sent': 'invited',
  'mail.removed': 'removed the sending mailbox',
  'mail.updated': 'set the sending mailbox to',
  'member.joined': 'joined the workspace',
  'member.removed': 'removed',
  'member.role_changed': 'changed the role of',
  'metric.created': 'added the metric',
  'metric.deleted': 'deleted the metric',
  'metric.updated': 'changed the metric',
  'notifications.updated': 'changed the notification settings',
  'recommendation.updated': 'updated the recommendation',
  'report.schedule_updated': 'changed the report schedule',
  'report.send_requested': 'sent a report',
  'user.password_changed': 'changed their password',
  'user.signed_in': 'signed in',
  'webhook.created': 'added the webhook',
  'webhook.deleted': 'deleted the webhook',
  'webhook.updated': 'changed the webhook',
  'workspace.updated': 'changed the workspace',
};

/** Falls back to the code itself, so a new action is never hidden. */
export function describeAction(action: string): string {
  return ACTIONS[action] ?? action.replace(/[._]/g, ' ');
}
