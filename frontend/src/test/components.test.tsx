import { screen } from '@testing-library/react';
import { axe } from 'vitest-axe';
import { describe, expect, it } from 'vitest';
import { ErrorAlert, PageHeader, ScoreGauge, SeverityChip, StatusChip, humanize } from '../components/common';
import { renderWithProviders } from './utils';

describe('common components', () => {
  it('renders an accessible score gauge', async () => {
    const { container } = renderWithProviders(<ScoreGauge score={82.4} label="Overall" />);
    expect(screen.getByRole('img', { name: 'Overall 82.4' })).toBeInTheDocument();
    expect(screen.getByText('82.4')).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });

  it('shows a dash when there is no score', () => {
    renderWithProviders(<ScoreGauge score={null} />);
    expect(screen.getByText('–')).toBeInTheDocument();
  });

  it('humanizes status and severity labels', () => {
    renderWithProviders(<><StatusChip status="non_compliant" /><SeverityChip severity="critical" /></>);
    expect(screen.getByText('Non-compliant')).toBeInTheDocument();
    expect(screen.getByText('Critical')).toBeInTheDocument();
    expect(humanize('approved_with_conditions')).toBe('Approved With Conditions');
  });

  it('shows the API error message and correlation reference', () => {
    const error = { response: { data: { error: { message: 'Mandatory critical controls failed' } }, headers: { 'x-correlation-id': 'abcdef123456' } } };
    renderWithProviders(<ErrorAlert error={error} />);
    expect(screen.getByRole('alert')).toHaveTextContent('Mandatory critical controls failed (ref abcdef12)');
  });

  it('page header uses a level-1 heading', async () => {
    const { container } = renderWithProviders(<PageHeader title="Architectures" subtitle="All submissions" />);
    expect(screen.getByRole('heading', { level: 1, name: 'Architectures' })).toBeInTheDocument();
    expect(await axe(container)).toHaveNoViolations();
  });
});
