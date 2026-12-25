import { AxiosError, type AxiosResponse } from 'axios';
import { describe, expect, it } from 'vitest';

import { connectionFailure, normalizeAccount } from '@/lib/api/accounts';
import { mockBackendAccount } from '@/test/mocks/backend';

describe('normalizeAccount', () => {
  it('maps display_name → name and last_sync → last_sync_at', () => {
    const account = normalizeAccount(mockBackendAccount);
    expect(account.name).toBe('Prod AWS');
    expect(account.last_sync_at).toBe('2026-11-13T10:00:00+00:00');
    expect(account.provider_account_id).toBe('123456789012');
    expect(account.last_sync_status).toBe('success');
    expect(account.error_message).toBeUndefined();
  });

  it('maps error status aliases', () => {
    const account = normalizeAccount({
      ...mockBackendAccount,
      last_sync_status: 'error',
      last_sync_error: 'IAM denied',
    });
    expect(account.last_sync_status).toBe('failed');
    expect(account.error_message).toBe('IAM denied');
  });
});

describe('connectionFailure', () => {
  it('keeps each missing permission the server reported', () => {
    const checks = [
      { name: 'ec2:DescribeVolumes', purpose: 'Find unattached disks', ok: false, error: 'No' },
    ];
    const error = new AxiosError('Request failed', undefined, undefined, undefined, {
      data: { error: 'Missing', code: 'connection_failed', checks },
      status: 400,
    } as AxiosResponse);
    expect(connectionFailure(error)).toEqual({ ok: false, message: 'Missing', checks });
  });

  it('has no list for other errors', () => {
    expect(connectionFailure(new Error('Network Error'))).toEqual({
      ok: false,
      message: 'Network Error',
      checks: [],
    });
  });
});
