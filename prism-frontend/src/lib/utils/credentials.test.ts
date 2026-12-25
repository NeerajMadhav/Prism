import { describe, expect, it } from 'vitest';

import { applyEdit, buildCredentials, defaultValues } from '@/lib/utils/credentials';

describe('buildCredentials', () => {
  it('names every missing required field and ignores optional ones', () => {
    const { errors } = buildCredentials('snowflake', defaultValues('snowflake'));
    expect(Object.keys(errors)).toEqual(['account_identifier', 'private_key']);
  });

  it('sends the Google key as an object, not as text', () => {
    const { credentials, errors } = buildCredentials('gcp', {
      ...defaultValues('gcp'),
      service_account_json: '{"type":"service_account"}',
      project_id: ' my-project ',
      dataset_id: 'billing',
    });
    expect(errors).toEqual({});
    expect(credentials.service_account_json).toEqual({ type: 'service_account' });
    expect(credentials.project_id).toBe('my-project');
  });

  it.each(['not json', '[]', '"text"'])('rejects %s as a Google key', (text) => {
    const { errors } = buildCredentials('gcp', { service_account_json: text });
    expect(errors.service_account_json).toContain('not valid JSON');
  });

  it('sends the credit price as a number', () => {
    const values = { ...defaultValues('snowflake'), credit_price_usd: '2.5' };
    expect(buildCredentials('snowflake', values).credentials.credit_price_usd).toBe(2.5);
    values.credit_price_usd = 'abc';
    expect(buildCredentials('snowflake', values).errors.credit_price_usd).toBeDefined();
  });
});

describe('applyEdit', () => {
  it('fills the project from the key but never overwrites one the user typed', () => {
    const key = '{"project_id":"from-key"}';
    expect(applyEdit({}, 'service_account_json', key).project_id).toBe('from-key');
    expect(applyEdit({ project_id: 'mine' }, 'service_account_json', key).project_id).toBe('mine');
  });
});
