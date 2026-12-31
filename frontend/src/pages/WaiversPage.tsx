import { Box, Button, Card, Dialog, DialogActions, DialogContent, DialogTitle, MenuItem, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { useApiMutation, useWaivers } from '../api/hooks';
import type { Waiver } from '../api/types';
import { ErrorAlert, Loading, PageHeader, StatusChip } from '../components/common';
import { useAuth } from '../store/auth';

export default function WaiversPage() {
  const [status, setStatus] = useState('');
  const { data, isLoading, error } = useWaivers(status || undefined);
  const can = useAuth((s) => s.can);
  const [active, setActive] = useState<{ w: Waiver; decision: 'approved' | 'rejected' } | null>(null);
  const [comment, setComment] = useState('');
  const decide = useApiMutation<{ id: string; decision: string; comment: string }>('post', (b) => `/waivers/${b.id}/decision`, [['waivers']], ({ decision, comment }) => ({ decision, comment }));
  const open = (w: Waiver, decision: 'approved' | 'rejected') => { setComment(''); decide.reset(); setActive({ w, decision }); };
  const close = () => { setComment(''); decide.reset(); setActive(null); };
  return (
    <Box>
      <PageHeader title="Waivers and exceptions" subtitle="Time-bound acceptance of a known gap, with an owner and compensating controls"
        actions={<TextField select size="small" label="Status" value={status} onChange={(e) => setStatus(e.target.value)} sx={{ minWidth: 160 }}>
          <MenuItem value="">All</MenuItem>{['requested', 'approved', 'rejected', 'expired', 'closed'].map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
        </TextField>} />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <Table aria-label="Waivers">
          <TableHead><TableRow><TableCell>Finding waived</TableCell><TableCell>Reason</TableCell><TableCell>Owner</TableCell><TableCell>Expires</TableCell><TableCell>Compensating controls</TableCell><TableCell>Requested by</TableCell><TableCell>Status</TableCell><TableCell /></TableRow></TableHead>
          <TableBody>
            {data?.items.map((w) => (
              <TableRow key={w.id}>
                <TableCell><code title={w.finding_ref ?? ''}>{w.finding_ref ? w.finding_ref.split('-').slice(-2).join('-') : '–'}</code> {w.finding_title}{w.finding_severity && <> · {w.finding_severity}</>}{w.architecture_name && <Typography variant="caption" display="block" color="text.secondary">{w.architecture_name} · {w.evaluation_reference}</Typography>}</TableCell>
                <TableCell>{w.reason}</TableCell><TableCell>{w.owner}</TableCell><TableCell>{w.expiry_date}</TableCell><TableCell>{w.compensating_controls ?? '–'}</TableCell>
                <TableCell>{w.requested_by}</TableCell><TableCell><StatusChip status={w.status} />{w.decision_comment && <Typography variant="caption" display="block" sx={{ mt: 0.5 }}>{w.decision_comment}</Typography>}</TableCell>
                <TableCell>
                  {w.status === 'requested' && can('waiver:approve') && w.locked_reason && <Typography variant="caption" color="text.secondary">Locked: {w.locked_reason}</Typography>}
                  {w.status === 'requested' && can('waiver:approve') && !w.locked_reason && (
                    <>
                      <Button size="small" onClick={() => open(w, 'approved')}>Approve</Button>
                      <Button size="small" color="error" onClick={() => open(w, 'rejected')}>Reject</Button>
                    </>
                  )}
                </TableCell>
              </TableRow>
            ))}
            {data && !data.items.length && <TableRow><TableCell colSpan={8}><Typography variant="body2" color="text.secondary">No waivers{status ? ` with status ${status}` : ''}.</Typography></TableCell></TableRow>}
          </TableBody>
        </Table>
      </Card>
      <Dialog open={!!active} onClose={close} fullWidth>
        <DialogTitle>{active?.decision === 'approved' ? 'Approve waiver' : 'Reject waiver'}</DialogTitle>
        <DialogContent>
          {active && (
            <Typography sx={{ mb: 1 }}>
              <code>{active.w.finding_ref}</code> {active.w.finding_title} · {active.w.architecture_name ?? 'Architecture'} · evaluation {active.w.evaluation_reference ?? active.w.evaluation_id} · owner {active.w.owner}, expires {active.w.expiry_date}
            </Typography>
          )}
          <ErrorAlert error={decide.error} />
          <TextField autoFocus fullWidth multiline minRows={3} label="Comment" value={comment} onChange={(e) => setComment(e.target.value)} sx={{ mt: 1 }} />
        </DialogContent>
        <DialogActions>
          <Button onClick={close}>Cancel</Button>
          <Button variant="contained" disabled={comment.length < 3} onClick={() => active && decide.mutate({ id: active.w.id, decision: active.decision, comment }, { onSuccess: () => { setActive(null); setComment(''); } })}>Confirm</Button>
        </DialogActions>
      </Dialog>
    </Box>
  );
}
