import { Alert, Box, Card, CardContent, Chip, CircularProgress, LinearProgress, Stack, Tooltip, Typography } from '@mui/material';
import type { ReactNode } from 'react';
import { errorMessage } from '../api/client';
import { severityColor, statusColor } from '../theme';

const FIXED: Record<string, string> = { minor_gaps: 'Minor gaps', significant_gaps: 'Significant gaps', non_compliant: 'Non-compliant' };
const ACRONYMS: Record<string, string> = { nfr: 'NFR', devops: 'DevOps', devsecops: 'DevSecOps', iam: 'IAM', api: 'API', ai: 'AI', dr: 'DR', arb: 'ARB', sql: 'SQL' };
const label = (s: string) =>
  FIXED[s] ?? s.replace(/_/g, ' ').replace(/\b\w+/g, (w) => ACRONYMS[w.toLowerCase()] ?? w[0].toUpperCase() + w.slice(1));

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: string; actions?: ReactNode }) {
  return (
    <Stack direction={{ xs: 'column', sm: 'row' }} justifyContent="space-between" alignItems={{ sm: 'center' }} spacing={2} sx={{ mb: 3 }}>
      <Box>
        <Typography variant="h4" component="h1">{title}</Typography>
        {subtitle && <Typography color="text.secondary">{subtitle}</Typography>}
      </Box>
      {actions && <Stack direction="row" spacing={1}>{actions}</Stack>}
    </Stack>
  );
}

export function SeverityChip({ severity }: { severity: string }) {
  return <Chip size="small" label={label(severity)} sx={{ bgcolor: severityColor[severity] ?? '#90a4ae', color: severity === 'medium' ? '#000' : '#fff' }} />;
}

export function StatusChip({ status }: { status: string | null | undefined }) {
  if (!status) return null;
  const color = statusColor[status];
  const generic: Record<string, 'default' | 'success' | 'warning' | 'error' | 'info' | 'primary'> = {
    completed: 'success', approved: 'success', running: 'info', queued: 'default', failed: 'error', rejected: 'error', cancelled: 'default',
    pending_review: 'warning', approved_with_conditions: 'success', changes_requested: 'warning', escalated: 'error', requested: 'warning',
    clean: 'success', infected: 'error', pending: 'warning', draft: 'default', submitted: 'info', evaluating: 'info', expired: 'default',
  };
  return color ? (
    <Chip size="small" label={label(status)} sx={{ bgcolor: color, color: '#fff' }} />
  ) : (
    <Chip size="small" label={label(status)} color={generic[status] ?? 'default'} variant={generic[status] ? 'filled' : 'outlined'} />
  );
}

export function DemoChip() {
  return (
    <Tooltip title="Fictional sample data seeded for local demos">
      <Chip size="small" label="DEMO" color="warning" variant="outlined" sx={{ fontWeight: 700 }} />
    </Tooltip>
  );
}

export function ScoreGauge({ score, size = 120, label: caption }: { score: number | null | undefined; size?: number; label?: string }) {
  const value = score ?? 0;
  const color = value >= 90 ? statusColor.compliant : value >= 75 ? statusColor.minor_gaps : value >= 60 ? statusColor.significant_gaps : statusColor.non_compliant;
  return (
    <Box sx={{ position: 'relative', display: 'inline-flex' }} role="img" aria-label={`${caption ?? 'Score'} ${score ?? 'not available'}`}>
      <CircularProgress aria-hidden variant="determinate" value={100} size={size} thickness={5} sx={{ color: 'action.hover', position: 'absolute' }} />
      <CircularProgress aria-hidden variant="determinate" value={value} size={size} thickness={5} sx={{ color }} />
      <Box aria-hidden sx={{ inset: 0, position: 'absolute', display: 'flex', flexDirection: 'column', alignItems: 'center', justifyContent: 'center' }}>
        <Typography variant={size > 100 ? 'h4' : 'h6'} fontWeight={800}>{score == null ? '–' : Number.isInteger(score) ? score : score.toFixed(1)}</Typography>
        {caption && <Typography variant="caption" color="text.secondary">{caption}</Typography>}
      </Box>
    </Box>
  );
}

export function StatCard({ title, value, icon, hint, color }: { title: string; value: ReactNode; icon?: ReactNode; hint?: string; color?: string }) {
  return (
    <Card sx={{ height: '100%', position: 'relative', overflow: 'hidden' }}>
      <Box sx={{ position: 'absolute', top: 0, left: 0, right: 0, height: 4, bgcolor: color ?? 'primary.main' }} />
      <CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center">
          <Box>
            <Typography variant="body2" color="text.secondary">{title}</Typography>
            <Typography variant="h4" fontWeight={800}>{value}</Typography>
            {hint && <Typography variant="caption" color="text.secondary">{hint}</Typography>}
          </Box>
          {icon && <Box sx={{ color: color ?? 'primary.main', opacity: 0.85, '& svg': { fontSize: 40 } }}>{icon}</Box>}
        </Stack>
      </CardContent>
    </Card>
  );
}

export function Loading() {
  return <LinearProgress aria-label="Loading" sx={{ my: 2 }} />;
}

export function ErrorAlert({ error }: { error: unknown }) {
  if (!error) return null;
  return <Alert severity="error" sx={{ my: 2 }}>{errorMessage(error)}</Alert>;
}

export function Section({ title, children, action }: { title: string; children: ReactNode; action?: ReactNode }) {
  return (
    <Card sx={{ height: '100%' }}>
      <CardContent>
        <Stack direction="row" justifyContent="space-between" alignItems="center" sx={{ mb: 1.5 }}>
          <Typography variant="h6" component="h2">{title}</Typography>
          {action}
        </Stack>
        {children}
      </CardContent>
    </Card>
  );
}

export const fmtDate = (s?: string | null) => (s ? new Date(s).toLocaleString() : '–');
export { label as humanize };
