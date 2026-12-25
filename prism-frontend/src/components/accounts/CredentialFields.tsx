/** PRISM FinOps — inputs for one provider's credentials. */

import { Field } from '@/components/common/Field';
import { Checkbox } from '@/components/ui/checkbox';
import { Input } from '@/components/ui/input';
import { Label } from '@/components/ui/label';
import { Textarea } from '@/components/ui/textarea';
import { applyEdit, CREDENTIAL_FIELDS, type CredentialValues } from '@/lib/utils/credentials';
import type { Provider } from '@/types/api';

interface CredentialFieldsProps {
  provider: Provider;
  values: CredentialValues;
  errors: Record<string, string>;
  onChange: (values: CredentialValues) => void;
}

export function CredentialFields({ provider, values, errors, onChange }: CredentialFieldsProps) {
  return CREDENTIAL_FIELDS[provider].map((field) => {
    const id = `credential-${field.name}`;
    const common = {
      id,
      value: values[field.name] ?? '',
      placeholder: field.placeholder,
      'aria-invalid': Boolean(errors[field.name]),
      autoComplete: 'off',
      spellCheck: false,
    };
    if (field.boolean) {
      return (
        <div key={field.name} className="flex items-start gap-2.5">
          <Checkbox
            id={id}
            className="mt-0.5"
            checked={values[field.name] === 'true'}
            onCheckedChange={(checked) =>
              onChange(applyEdit(values, field.name, String(checked === true)))
            }
          />
          <div className="space-y-1">
            <Label htmlFor={id}>{field.label}</Label>
            <p className="text-xs text-muted-foreground">{field.help}</p>
          </div>
        </div>
      );
    }
    return (
      <Field
        key={field.name}
        id={id}
        label={field.optional ? `${field.label} (optional)` : field.label}
        help={field.help}
        error={errors[field.name]}
      >
        {field.multiline ? (
          <Textarea
            {...common}
            className="max-h-48 min-h-28 font-mono text-xs md:text-xs"
            onChange={(e) => onChange(applyEdit(values, field.name, e.target.value))}
          />
        ) : (
          <Input
            {...common}
            type={field.secret ? 'password' : 'text'}
            inputMode={field.number ? 'decimal' : undefined}
            // Browsers ignore "off" for passwords and would offer the user's own.
            autoComplete={field.secret ? 'new-password' : 'off'}
            onChange={(e) => onChange(applyEdit(values, field.name, e.target.value))}
          />
        )}
      </Field>
    );
  });
}
