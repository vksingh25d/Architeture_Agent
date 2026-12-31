import { Box, Button, Card, Stack, Table, TableBody, TableCell, TableHead, TablePagination, TableRow, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { api } from '../api/client';
import { useAudit } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, fmtDate } from '../components/common';
import { formatItem } from '../utils/format';

export default function AuditPage() {
  const [page, setPage] = useState(0);
  const [actor, setActor] = useState('');
  const [action, setAction] = useState('');
  const { data, isLoading, error } = useAudit({ page: page + 1, page_size: 25, actor, action });
  async function exportCsv() {
    const all: NonNullable<typeof data>['items'] = [];
    for (let pg = 1; pg <= 200; pg++) {
      const { data: res } = await api.get('/audit-logs', { params: { page: pg, page_size: 100, actor: actor || undefined, action: action || undefined } });
      all.push(...res.items);
      if (res.items.length < 100 || all.length >= (res.total ?? Infinity)) break;
    }
    const rows = [['time', 'actor', 'action', 'entity_type', 'entity_id', 'correlation_id', 'details'], ...all.map((a) => [a.timestamp, a.actor, a.action, a.entity_type, (a as { entity_id?: string | null }).entity_id ?? '', a.correlation_id ?? '', a.details ? JSON.stringify(a.details) : ''])];
    const csv = rows.map((r) => r.map((c) => `"${String(c).replace(/"/g, '""')}"`).join(',')).join('\n');
    const link = document.createElement('a');
    link.href = URL.createObjectURL(new Blob([csv], { type: 'text/csv' }));
    link.download = 'audit-trail.csv';
    link.click();
  }
  return (
    <Box>
      <PageHeader title="Audit trail" subtitle="Who did what and when: uploads, evaluations, reviews, approvals, waivers and reports"
        actions={<Stack direction="row" spacing={1}>
          <TextField size="small" label="Actor email" value={actor} onChange={(e) => { setActor(e.target.value); setPage(0); }} />
          <TextField size="small" label="Action prefix" placeholder="approval." value={action} onChange={(e) => { setAction(e.target.value); setPage(0); }} />
          <Button onClick={exportCsv} disabled={!data?.items.length}>Export CSV</Button>
        </Stack>} />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <Table size="small" aria-label="Audit log">
          <TableHead><TableRow><TableCell>Time</TableCell><TableCell>Actor</TableCell><TableCell>Action</TableCell><TableCell>Entity</TableCell><TableCell>Correlation ID</TableCell><TableCell>Details</TableCell></TableRow></TableHead>
          <TableBody>
            {data?.items.map((a) => (
              <TableRow key={a.id}>
                <TableCell sx={{ whiteSpace: 'nowrap' }}>{fmtDate(a.timestamp)}</TableCell><TableCell>{a.actor}</TableCell><TableCell><code>{a.action}</code></TableCell>
                <TableCell>{a.entity_type}{(a as { entity_id?: string | null }).entity_id && <Typography variant="caption" display="block"><code>{(a as { entity_id?: string | null }).entity_id}</code></Typography>}</TableCell>
                <TableCell><code style={{ fontSize: 11 }}>{a.correlation_id ?? '–'}</code></TableCell>
                <TableCell sx={{ maxWidth: 420, fontSize: 12, wordBreak: 'break-word' }}>{a.details ? formatItem(a.details) : ''}</TableCell>
              </TableRow>
            ))}
            {data && !data.items.length && (
              <TableRow><TableCell colSpan={6}><Typography variant="body2" color="text.secondary">No audit entries match these filters. <Button size="small" onClick={() => { setActor(''); setAction(''); setPage(0); }}>Reset filters</Button></Typography></TableCell></TableRow>
            )}
          </TableBody>
        </Table>
        <TablePagination component="div" count={data?.total ?? 0} page={page} rowsPerPage={25} rowsPerPageOptions={[25]} onPageChange={(_, p) => setPage(p)} />
      </Card>
    </Box>
  );
}
