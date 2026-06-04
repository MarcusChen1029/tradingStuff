import { render, screen } from '@testing-library/react';
import { describe, expect, it } from 'vitest';
import { StepRail } from './WizardSteps';

describe('StepRail', () => {
  it('marks the current step', () => {
    render(<StepRail steps={['Basics', 'Features', 'Model']} current={1} />);
    expect(screen.getByText('Features')).toHaveAttribute('aria-current', 'step');
    expect(screen.getByText('Basics')).not.toHaveAttribute('aria-current');
  });
});
