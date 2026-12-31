import { Alert, Box, Button, Card, CardActions, CardContent, Grid, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { useNavigate } from 'react-router-dom';
import { useApprovals, usePendingReviews } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, ScoreGauge, Section, StatusChip, fmtDate } from '../components/common';

export default function ReviewsPage() {
  const { data, isLoading, error } = usePendingReviews();
  const { data: approvals } = useApprovals();
  const nav = useNavigate();
  return (
    <Box>
      <PageHeader title="Architecture Review Board" subtitle="Evaluations waiting for a human decision. Agents recommend; people approve." />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      {data && !data.length && <Alert severity="success">No reviews pending.</Alert>}
      <Grid container spacing={2} sx={{ mb: 3 }}>
        {data?.map((e) => (
          <Grid key={e.id} size={{ xs: 12, md: 6, lg: 4 }}>
            <Card>
              <CardContent>
                <Stack direction="row" spacing={2} alignItems="center">
                  <ScoreGauge score={e.overall_score} size={72} />
                  <Box>
                    <Typography variant="h6">{e.architecture_name}</Typography>
                    <Typography variant="body2" color="text.secondary">{e.reference}</Typography>
                    <Stack direction="row" spacing={1} sx={{ mt: 1 }}><StatusChip status={e.outcome} />{e.auto_approval_blocked && <StatusChip status="approval_blocked" />}</Stack>
                  </Box>
                </Stack>
                {e.auto_approval_blocked && <Alert severity="error" sx={{ mt: 2 }}>A mandatory critical control failed. It needs a waiver or a fix before approval.</Alert>}
              </CardContent>
              <CardActions><Button onClick={() => nav(`/evaluations/${e.id}?tab=decision`)}>Review and decide</Button></CardActions>
            </Card>
          </Grid>
        ))}
      </Grid>
      <Section title="Decision history">
        <Table size="small" aria-label="Decision history">
          <TableHead><TableRow><TableCell>Date</TableCell><TableCell>Architecture</TableCell><TableCell>Decision</TableCell><TableCell>By</TableCell><TableCell>Comments</TableCell><TableCell>Conditions</TableCell></TableRow></TableHead>
          <TableBody>
            {approvals?.items.map((a) => (
              <TableRow key={a.id} hover onClick={() => nav(`/evaluations/${a.evaluation_id}`)} sx={{ cursor: 'pointer' }}>
                <TableCell>{fmtDate(a.created_date)}</TableCell><TableCell>{a.architecture_name ?? '–'}<Typography variant="caption" display="block" color="text.secondary">{a.evaluation_reference}</Typography></TableCell><TableCell><StatusChip status={a.decision} /></TableCell><TableCell>{a.decided_by}</TableCell>
                <TableCell>{a.comments}</TableCell><TableCell>{a.conditions.join('; ')}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </Box>
  );
}
