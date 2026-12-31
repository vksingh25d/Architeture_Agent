import { Code, Description, GridOn, PictureAsPdf } from '@mui/icons-material';
import { Box, Button, Card, Stack, Table, TableBody, TableCell, TableHead, TableRow } from '@mui/material';
import { download } from '../api/client';
import { useEvaluations } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, StatusChip } from '../components/common';

export const FORMATS = [
  { fmt: 'pdf', label: 'PDF', icon: <PictureAsPdf /> },
  { fmt: 'xlsx', label: 'Excel', icon: <GridOn /> },
  { fmt: 'html', label: 'HTML', icon: <Description /> },
  { fmt: 'json', label: 'JSON', icon: <Code /> },
];

export function ReportButtons({ evaluationId, name }: { evaluationId: string; name: string }) {
  return (
    <Stack direction="row" spacing={1}>
      {FORMATS.map((f) => (
        <Button key={f.fmt} size="small" variant="outlined" startIcon={f.icon} onClick={() => download(`/evaluations/${evaluationId}/report?format=${f.fmt}`, `${name}.${f.fmt}`)}>
          {f.label}
        </Button>
      ))}
    </Stack>
  );
}

export default function ReportsPage() {
  const { data, isLoading, error } = useEvaluations({ status: 'completed', page_size: 100 });
  return (
    <Box>
      <PageHeader title="Reports" subtitle="Executive summary, domain scores, gaps, evidence and recommendations in PDF, Excel, HTML or JSON" />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <Table aria-label="Reports">
          <TableHead><TableRow><TableCell>Architecture</TableCell><TableCell>Evaluation</TableCell><TableCell>Score</TableCell><TableCell>Outcome</TableCell><TableCell>Download</TableCell></TableRow></TableHead>
          <TableBody>
            {data?.items.map((e) => (
              <TableRow key={e.id}>
                <TableCell>{e.architecture_name}</TableCell><TableCell>{e.reference}</TableCell><TableCell>{e.overall_score}</TableCell>
                <TableCell><StatusChip status={e.outcome} /></TableCell>
                <TableCell><ReportButtons evaluationId={e.id} name={e.reference} /></TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </Box>
  );
}
