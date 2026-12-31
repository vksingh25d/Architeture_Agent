import { Box, Card, Stack, Table, TableBody, TableCell, TableHead, TablePagination, TableRow, TextField } from '@mui/material';
import { useState } from 'react';
import { useAudit } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, fmtDate } from '../components/common';

export default function AuditPage() {
  const [page, setPage] = useState(0);
  const [actor, setActor] = useState('');
  const [action, setAction] = useState('');
  const { data, isLoading, error } = useAudit({ page: page + 1, page_size: 25, actor, action });
  return (
    <Box>
      <PageHeader title="Audit trail" subtitle="Who did what and when: uploads, evaluations, reviews, approvals, waivers and reports"
        actions={<Stack direction="row" spacing={1}>
          <TextField size="small" label="Actor email" value={actor} onChange={(e) => { setActor(e.target.value); setPage(0); }} />
          <TextField size="small" label="Action prefix" placeholder="approval." value={action} onChange={(e) => { setAction(e.target.value); setPage(0); }} />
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
                <TableCell>{a.entity_type}</TableCell><TableCell><code>{a.correlation_id?.slice(0, 8) ?? '–'}</code></TableCell>
                <TableCell sx={{ maxWidth: 420, fontFamily: 'monospace', fontSize: 12, wordBreak: 'break-all' }}>{a.details ? JSON.stringify(a.details) : ''}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
        <TablePagination component="div" count={data?.total ?? 0} page={page} rowsPerPage={25} rowsPerPageOptions={[25]} onPageChange={(_, p) => setPage(p)} />
      </Card>
    </Box>
  );
}
