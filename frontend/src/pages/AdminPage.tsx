import { Box, Chip, Grid, MenuItem, Select, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api, errorMessage } from '../api/client';
import { useAdapters, useDemoUsers } from '../api/hooks';
import { PageHeader, Section } from '../components/common';

const AZURE: Record<string, string> = {
  storage: 'Azure Blob Storage (managed identity, private endpoint)', queue: 'Azure Service Bus (peek-lock, dead-letter)', llm: 'Azure OpenAI (managed identity, JSON mode)',
  search: 'Azure AI Search (hybrid + semantic ranker)', document_intelligence: 'Azure AI Document Intelligence (prebuilt-layout)', malware_scanning: 'Microsoft Defender for Storage',
};

const ALL_ROLES = ['Enterprise Architect', 'Solution Architect', 'Security Architect', 'Cloud Architect', 'Data Architect', 'Integration Architect', 'ARB Reviewer', 'Project Team Member', 'Administrator', 'Auditor'];

function RoleEditor({ user }: { user: { email: string; roles: string[] } }) {
  const qc = useQueryClient();
  const [error, setError] = useState<string>();
  async function save(roles: string[]) {
    setError(undefined);
    try {
      await api.put(`/admin/users/${encodeURIComponent(user.email)}/roles`, { roles });
      await qc.invalidateQueries({ queryKey: ['demo-users'] });
    } catch (e) {
      setError(errorMessage(e));
    }
  }
  return (
    <Box sx={{ mt: 0.5 }}>
      <Select multiple size="small" fullWidth value={user.roles} inputProps={{ 'aria-label': `Roles for ${user.email}` }}
        onChange={(e) => save(typeof e.target.value === 'string' ? e.target.value.split(',') : e.target.value)}
        renderValue={(v) => <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.5 }}>{v.map((r) => <Chip key={r} size="small" label={r} />)}</Stack>}>
        {ALL_ROLES.map((r) => <MenuItem key={r} value={r}>{r}</MenuItem>)}
      </Select>
      {error && <Typography color="error" variant="caption" role="alert">{error}</Typography>}
    </Box>
  );
}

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
                <RoleEditor user={u} />
              </Box>
            ))}
            {!users?.length && <Typography color="text.secondary">Users are managed in Microsoft Entra ID (app roles).</Typography>}
          </Section>
        </Grid>
      </Grid>
    </Box>
  );
}
