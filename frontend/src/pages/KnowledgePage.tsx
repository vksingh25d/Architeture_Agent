import { Search } from '@mui/icons-material';
import { Alert, Box, Card, CardContent, Chip, InputAdornment, MenuItem, Stack, TextField, Typography } from '@mui/material';
import { useDeferredValue, useState } from 'react';
import { useKnowledgeSearch } from '../api/hooks';
import { STANDARD_DOMAINS } from './StandardsPage';
import { ErrorAlert, Loading, PageHeader, humanize } from '../components/common';

export default function KnowledgePage() {
  const [q, setQ] = useState('database private endpoint public network access');
  const [domain, setDomain] = useState('');
  const deferred = useDeferredValue(q);
  const { data, isFetching, error } = useKnowledgeSearch(deferred, domain || undefined);
  return (
    <Box>
      <PageHeader title="Knowledge search" subtitle="The same hybrid retrieval the agents use: keyword (BM25) + vector, fused and filtered to approved, effective versions" />
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 2 }}>
        <TextField fullWidth label="Ask the standards" value={q} onChange={(e) => setQ(e.target.value)}
          slotProps={{ input: { startAdornment: <InputAdornment position="start"><Search /></InputAdornment> } }} />
        <TextField select label="Domain" value={domain} onChange={(e) => setDomain(e.target.value)} sx={{ minWidth: 180 }}>
          <MenuItem value="">All</MenuItem>{STANDARD_DOMAINS.map((d) => <MenuItem key={d} value={d}>{humanize(d)}</MenuItem>)}
        </TextField>
      </Stack>
      {isFetching && <Loading />}
      <ErrorAlert error={error} />
      {data && <Typography variant="caption" color="text.secondary">Provider: {data.provider}</Typography>}
      {data && !data.results.length && <Alert severity="warning" sx={{ mt: 1 }}>Insufficient evidence: no approved standard matches. Agents report this rather than guess.</Alert>}
      <Stack spacing={1.5} sx={{ mt: 1 }}>
        {data?.results.map((r: any, i: number) => (
          <Card key={i}>
            <CardContent>
              <Typography variant="subtitle1" sx={{ fontWeight: 600, mb: 0.5 }}>{r.standard_name}</Typography>
              <Stack direction="row" spacing={1} alignItems="center" sx={{ mb: 1, flexWrap: 'wrap', gap: 1 }}>
                <Chip color="primary" label={r.citation} /><Chip size="small" label={humanize(r.domain)} />
                <Chip size="small" variant="outlined" label={`RRF ${r.score.toFixed(4)}`} />
                <Chip size="small" variant="outlined" label={`keyword #${r.keyword_rank ?? '–'} · vector #${r.vector_rank ?? '–'}`} />
              </Stack>
              <Typography variant="body2" sx={{ whiteSpace: 'pre-wrap' }}>{r.text}</Typography>
            </CardContent>
          </Card>
        ))}
      </Stack>
    </Box>
  );
}
