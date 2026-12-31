import { Box, Card, Chip, MenuItem, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TablePagination, TableRow, TextField } from '@mui/material';
import { useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { useEvaluations } from '../api/hooks';
import { DemoChip, ErrorAlert, Loading, PageHeader, StatusChip, fmtDate } from '../components/common';

export default function EvaluationsPage() {
  const [page, setPage] = useState(0);
  const [status, setStatus] = useState('');
  const [params, setParams] = useSearchParams();
  const drill = Object.fromEntries(['outcome', 'gap', 'gap_domain', 'score_domain', 'month', 'risk', 'business_domain'].flatMap((k) => (params.get(k) ? [[k, params.get(k) as string]] : [])));
  const { data, isLoading, error } = useEvaluations({ page: page + 1, page_size: 20, status, ...drill });
  const nav = useNavigate();
  return (
    <Box>
      <PageHeader title="Evaluations" subtitle="Every agent evaluation run, with scores and outcome"
        actions={
          <TextField select size="small" label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(0); }} sx={{ minWidth: 160 }}>
            <MenuItem value="">All</MenuItem>
            {['queued', 'running', 'completed', 'failed', 'cancelled'].map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
          </TextField>
        } />
      {Object.keys(drill).length > 0 && (
        <Stack direction="row" sx={{ gap: 1, mb: 2, flexWrap: 'wrap' }}>
          {Object.entries(drill).map(([k, v]) => <Chip key={k} label={`${k.replace('_', ' ')}: ${v.replace(/_/g, ' ')}`} onDelete={() => { params.delete(k); setParams(params); setPage(0); }} />)}
        </Stack>
      )}
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <TableContainer>
          <Table aria-label="Evaluations">
            <TableHead><TableRow><TableCell>Reference</TableCell><TableCell>Architecture</TableCell><TableCell>Status</TableCell><TableCell align="right">Overall score</TableCell><TableCell>Outcome</TableCell><TableCell>Started</TableCell><TableCell align="right">Duration</TableCell></TableRow></TableHead>
            <TableBody>
              {data?.items.map((e) => (
                <TableRow key={e.id} hover onClick={() => nav(`/evaluations/${e.id}`)} sx={{ cursor: 'pointer' }}>
                  <TableCell><Stack direction="row" spacing={1} alignItems="center"><span>{e.reference}</span>{e.is_demo && <DemoChip />}</Stack></TableCell>
                  <TableCell>{e.architecture_name}</TableCell>
                  <TableCell><StatusChip status={e.status} /></TableCell>
                  <TableCell align="right">{e.overall_score ?? '–'}</TableCell>
                  <TableCell><StatusChip status={e.outcome} /></TableCell>
                  <TableCell>{fmtDate(e.started_at)}</TableCell>
                  <TableCell align="right">{e.duration_seconds != null ? `${e.duration_seconds.toFixed(2)}s` : '–'}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </TableContainer>
        <TablePagination component="div" count={data?.total ?? 0} page={page} rowsPerPage={20} rowsPerPageOptions={[20]} onPageChange={(_, p) => setPage(p)} />
      </Card>
    </Box>
  );
}
