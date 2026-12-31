import { Box, Chip, Grid, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { useAdapters, useDemoUsers } from '../api/hooks';
import { PageHeader, Section } from '../components/common';

const AZURE: Record<string, string> = {
  storage: 'Azure Blob Storage (managed identity, private endpoint)', queue: 'Azure Service Bus (peek-lock, dead-letter)', llm: 'Azure OpenAI (managed identity, JSON mode)',
  search: 'Azure AI Search (hybrid + semantic ranker)', document_intelligence: 'Azure AI Document Intelligence (prebuilt-layout)', malware_scanning: 'Microsoft Defender for Storage',
};

export default function AdminPage() {
  const { data } = useAdapters();
  const { data: users } = useDemoUsers();
  return (
    <Box>
      <PageHeader title="Administration" subtitle="Runtime adapters, environment and role assignments" />
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, lg: 7 }}>
          <Section title={`Adapters · ${data?.environment ?? ''} · auth ${data?.auth_mode ?? ''}`}>
            <Table size="small" aria-label="Adapters">
              <TableHead><TableRow><TableCell>Capability</TableCell><TableCell>Active adapter</TableCell><TableCell>Azure target</TableCell></TableRow></TableHead>
              <TableBody>
                {Object.entries(data?.adapters ?? {}).map(([k, v]) => (
                  <TableRow key={k}>
                    <TableCell>{k.replace(/_/g, ' ')}</TableCell>
                    <TableCell><Chip size="small" color={/mock|local|in-process/i.test(v) ? 'warning' : 'success'} label={v} /></TableCell>
                    <TableCell><Typography variant="body2" color="text.secondary">{AZURE[k]}</Typography></TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
            <Typography variant="caption" color="text.secondary">Set AEA_* environment variables (see backend/.env.example) to switch each adapter to Azure.</Typography>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 5 }}>
          <Section title="Users and roles">
            {users?.map((u) => (
              <Box key={u.email} sx={{ py: 1, borderBottom: 1, borderColor: 'divider' }}>
                <Typography fontWeight={600}>{u.display_name}</Typography>
                <Typography variant="caption" color="text.secondary">{u.email}</Typography>
                <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.5, mt: 0.5 }}>{u.roles.map((r) => <Chip key={r} size="small" label={r} />)}</Stack>
              </Box>
            ))}
            {!users?.length && <Typography color="text.secondary">Users are managed in Microsoft Entra ID (app roles).</Typography>}
          </Section>
        </Grid>
      </Grid>
    </Box>
  );
}
