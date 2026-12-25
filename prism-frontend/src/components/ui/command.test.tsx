import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';

import { CommandDialog, CommandInput, CommandItem, CommandList } from '@/components/ui/command';

describe('CommandDialog', () => {
  it('opens with its input and items instead of crashing', () => {
    render(
      <CommandDialog open>
        <CommandInput placeholder="Search" />
        <CommandList>
          <CommandItem>Dashboard</CommandItem>
        </CommandList>
      </CommandDialog>,
    );
    expect(screen.getByPlaceholderText('Search')).toBeTruthy();
    expect(screen.getByText('Dashboard')).toBeTruthy();
  });
});
