import { Alert, Box, Chip, Grid, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useCompare, useEvaluations } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, ScoreGauge, Section, humanize } from '../components/common';

export default function ComparePage() {
  const [params] = useSearchParams();
  const [a, setA] = useState(params.get('a') ?? '');
  const [b, setB] = useState(params.get('b') ?? '');
  const { data: evals } = useEvaluations({ status: 'completed', page_size: 100 });
  const { data, isLoading, error } = useCompare(a, b);
  const options = evals?.items ?? [];
  const chart = data ? data.a.scores.map((s: any) => ({ domain: humanize(s.domain), before: s.score, after: data.b.scores.find((x: any) => x.domain === s.domain)?.score })) : [];
  const picker = (label: string, value: string, set: (v: string) => void) => (
    <TextField select fullWidth label={label} value={value} onChange={(e) => set(e.target.value)}>
      {options.map((e) => <MenuItem key={e.id} value={e.id}>{e.architecture_name} · {e.reference} · {e.overall_score}</MenuItem>)}
    </TextField>
  );
  return (
    <Box>
      <PageHeader title="Compare evaluations" subtitle="See what changed between two versions or two architectures" />
      <Grid container spacing={2} sx={{ mb: 2 }}>
        <Grid size={{ xs: 12, md: 6 }}>{picker('Baseline (A)', a, setA)}</Grid>
        <Grid size={{ xs: 12, md: 6 }}>{picker('Comparison (B)', b, setB)}</Grid>
      </Grid>
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      {!data && <Alert severity="info">Pick two completed evaluations to compare scores and gaps.</Alert>}
      {data && (
        <Grid container spacing={2}>
          <Grid size={{ xs: 12, md: 4 }}>
            <Section title="Overall">
              <Stack direction="row" spacing={3} justifyContent="center" alignItems="center">
                <ScoreGauge score={data.a.overall_score} label="A" />
                <Typography variant="h5" color={data.score_delta >= 0 ? 'success.main' : 'error.main'}>{data.score_delta >= 0 ? '+' : ''}{data.score_delta}</Typography>
                <ScoreGauge score={data.b.overall_score} label="B" />
              </Stack>
            </Section>
          </Grid>
          <Grid size={{ xs: 12, md: 8 }}>
            <Section title="Domain scores">
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={chart}><CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="domain" /><YAxis domain={[0, 100]} /><Tooltip /><Legend />
                  <Bar dataKey="before" name="A" fill="#94a3b8" /><Bar dataKey="after" name="B" fill="#4f46e5" /></BarChart>
              </ResponsiveContainer>
            </Section>
          </Grid>
          {[['Resolved in B', data.resolved, 'success'], ['New gaps in B', data.new_gaps, 'error'], ['Still open', data.persisting, 'warning'], ['Waived in A', (data as { waived?: { a?: string[] } }).waived?.a ?? [], 'info'], ['Waived in B', (data as { waived?: { b?: string[] } }).waived?.b ?? [], 'info']].map(([title, items, color]) => (
            <Grid key={title as string} size={{ xs: 12, md: 3 }}>
              <Section title={`${title} (${(items as string[]).length})`}>
                <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
                  {(items as string[]).map((i) => <Chip key={i} label={i} color={color as any} variant="outlined" />)}
                </Stack>
              </Section>
            </Grid>
          ))}
          <Grid size={{ xs: 12 }}>
            <Section title="Governance">
              <Stack direction={{ xs: 'column', md: 'row' }} sx={{ gap: 3 }}>
                {(['a', 'b'] as const).map((k) => {
                  const g = (data as { governance?: Record<'a' | 'b', { decisions: { decision: string; decided_by: string }[]; reviewed_findings: number; waived_findings: number; open_blocking_findings: number }> }).governance?.[k];
                  const last = g?.decisions.at(-1);
                  return (
                    <Box key={k} sx={{ flex: 1 }}>
                      <Typography variant="subtitle2">{k.toUpperCase()}</Typography>
                      <Typography variant="body2">ARB decision: {last ? `${last.decision.replace(/_/g, ' ')} by ${last.decided_by}` : 'none yet'}</Typography>
                      <Typography variant="body2">Reviewed findings: {g?.reviewed_findings ?? 0} · Waived: {g?.waived_findings ?? 0} · Open blockers: {g?.open_blocking_findings ?? 0}</Typography>
                    </Box>
                  );
                })}
              </Stack>
            </Section>
          </Grid>
        </Grid>
      )}
    </Box>
  );
}
