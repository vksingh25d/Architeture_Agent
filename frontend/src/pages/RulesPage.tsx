import { Box, Card, Chip, Table, TableBody, TableCell, TableHead, TableRow } from '@mui/material';
import { useRules } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, SeverityChip, humanize } from '../components/common';

export default function RulesPage() {
  const { data, isLoading, error } = useRules();
  return (
    <Box>
      <PageHeader title="Deterministic rules" subtitle="Versioned, testable checks that run on the canonical model before any LLM reasoning" />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <Table aria-label="Rules">
          <TableHead><TableRow><TableCell>Rule</TableCell><TableCell>Name</TableCell><TableCell>Domain</TableCell><TableCell>Severity</TableCell><TableCell>Standard</TableCell><TableCell>Type</TableCell><TableCell>Mandatory</TableCell><TableCell>Version</TableCell></TableRow></TableHead>
          <TableBody>
            {data?.map((r) => (
              <TableRow key={r.id}>
                <TableCell><code>{r.rule_id}</code></TableCell><TableCell title={r.description}>{r.name}</TableCell><TableCell>{humanize(r.domain)}</TableCell>
                <TableCell><SeverityChip severity={r.severity} /></TableCell><TableCell>{r.standard_id}</TableCell><TableCell>{r.rule_type}</TableCell>
                <TableCell>{r.is_mandatory ? <Chip size="small" color="error" label="Mandatory" /> : '–'}</TableCell><TableCell>v{r.version}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
    </Box>
  );
}
