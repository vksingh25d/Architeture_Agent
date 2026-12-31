import { SmartToy } from '@mui/icons-material';
import { Box, Card, CardContent, Chip, Grid, Slider, Stack, Switch, Typography, FormControlLabel } from '@mui/material';
import { useApiMutation, useAgents } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, humanize } from '../components/common';
import { useAuth } from '../store/auth';

export default function AgentsPage() {
  const { data, isLoading, error } = useAgents();
  const can = useAuth((s) => s.can)('agent:manage');
  const update = useApiMutation<{ id: string; weight?: number; is_enabled?: boolean }>('patch', (b) => `/agents/${b.id}`, [['agents']], (b) => ({ weight: b.weight, is_enabled: b.is_enabled }));
  const total = data?.filter((a) => a.is_enabled).reduce((s, a) => s + a.weight, 0) ?? 0;
  return (
    <Box>
      <PageHeader title="Evaluation agents" subtitle="The supervisor plans the run; specialist agents evaluate their domain; the consolidator merges and de-duplicates." />
      {isLoading && <Loading />}
      <ErrorAlert error={error ?? update.error} />
      <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>Enabled weights total {Math.round(total * 100)}% (normalised at scoring time).</Typography>
      <Typography variant="caption" color="text.secondary" sx={{ display: "block", mb: 2 }}>A template with its own scoring weights overrides these weights for evaluations that use it.</Typography>
      <Grid container spacing={2}>
        {data?.map((a) => (
          <Grid key={a.id} size={{ xs: 12, md: 6, lg: 4 }}>
            <Card sx={{ height: '100%', opacity: a.is_enabled ? 1 : 0.6 }}>
              <CardContent>
                <Stack direction="row" spacing={1.5} alignItems="center">
                  <SmartToy color="primary" />
                  <Box sx={{ flex: 1 }}><Typography fontWeight={700}>{a.name}</Typography><Typography variant="caption" color="text.secondary">{a.code} · v{a.version} · {humanize(a.domain)}</Typography></Box>
                  <FormControlLabel label="" control={<Switch checked={a.is_enabled} disabled={!can} onChange={(e) => update.mutate({ id: a.id, is_enabled: e.target.checked })} inputProps={{ 'aria-label': `Enable ${a.name}` }} />} />
                </Stack>
                <Typography variant="body2" sx={{ my: 1.5 }}>{a.description}</Typography>
                <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.5, mb: 1.5 }}>{a.responsibilities.map((r) => <Chip key={r} size="small" label={r} />)}</Stack>
                {a.weight > 0 && (
                  <Box>
                    <Typography variant="caption">Scoring weight {Math.round(a.weight * 100)}%</Typography>
                    <Slider size="small" value={a.weight * 100} min={0} max={40} step={1} disabled={!can} aria-label={`${a.name} weight`}
                      onChangeCommitted={(_, v) => update.mutate({ id: a.id, weight: (v as number) / 100 })} />
                  </Box>
                )}
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>
    </Box>
  );
}
