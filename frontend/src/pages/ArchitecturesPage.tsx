import { Add, Search } from '@mui/icons-material';
import { Box, Button, Card, InputAdornment, MenuItem, Stack, Table, TableBody, TableCell, TableContainer, TableHead, TablePagination, TableRow, TableSortLabel, TextField , Chip } from '@mui/material';
import { useDeferredValue, useState } from 'react';
import { Link as RouterLink, useNavigate, useSearchParams } from 'react-router-dom';
import { useArchitectures } from '../api/hooks';
import { DemoChip, ErrorAlert, Loading, PageHeader, StatusChip, fmtDate, humanize } from '../components/common';
import { useAuth } from '../store/auth';

export const ARCH_TYPES = ['solution', 'application', 'integration', 'data', 'infrastructure', 'cloud', 'security', 'ai_ml'];
const STATUSES = ['draft', 'submitted', 'evaluating', 'pending_review', 'approved', 'approved_with_conditions', 'rejected', 'changes_requested', 'escalated', 'deferred', 'evaluation_failed'];

export default function ArchitecturesPage() {
  const [page, setPage] = useState(0);
  const [params] = useSearchParams();
  const [search, setSearch] = useState(params.get('search') ?? '');
  const [status, setStatus] = useState(params.get('status') ?? '');
  const [businessDomain, setBusinessDomain] = useState(params.get('business_domain') ?? '');
  const [type, setType] = useState('');
  const [sort, setSort] = useState('-modified_date');
  const q = useDeferredValue(search);
  const { data, isLoading, error } = useArchitectures({ page: page + 1, page_size: 20, search: q, status, architecture_type: type, sort, domain: businessDomain || undefined });
  const nav = useNavigate();
  const can = useAuth((s) => s.can);
  const sortBy = (field: string) => setSort(sort === field ? `-${field}` : field);
  const head = (field: string, title: string) => (
    <TableSortLabel active={sort.replace('-', '') === field} direction={sort.startsWith('-') ? 'desc' : 'asc'} onClick={() => sortBy(field)}>{title}</TableSortLabel>
  );
  return (
    <Box>
      <PageHeader title="Architectures" subtitle="Submitted solution, integration, data, cloud and AI architectures"
        actions={can('architecture:write') && <Button variant="contained" startIcon={<Add />} component={RouterLink} to="/architectures/new">Submit architecture</Button>} />
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 2 }}>
        <TextField fullWidth size="small" label="Search name, reference or application" value={search} onChange={(e) => { setSearch(e.target.value); setPage(0); }}
          slotProps={{ input: { startAdornment: <InputAdornment position="start"><Search /></InputAdornment> } }} />
        <TextField select size="small" label="Status" value={status} onChange={(e) => { setStatus(e.target.value); setPage(0); }} sx={{ minWidth: 200 }}>
          <MenuItem value="">All</MenuItem>{STATUSES.map((s) => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
        </TextField>
        <TextField select size="small" label="Type" value={type} onChange={(e) => { setType(e.target.value); setPage(0); }} sx={{ minWidth: 160 }}>
          <MenuItem value="">All</MenuItem>{ARCH_TYPES.map((s) => <MenuItem key={s} value={s}>{humanize(s)}</MenuItem>)}
        </TextField>
      </Stack>
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      {businessDomain && <Chip sx={{ mb: 2 }} label={`Business domain: ${businessDomain}`} onDelete={() => setBusinessDomain('')} />}
      <Card>
        <TableContainer>
          <Table aria-label="Architectures">
            <TableHead><TableRow>
              <TableCell>{head('name', 'Name')}</TableCell><TableCell>Reference</TableCell><TableCell>{head('domain', 'Domain')}</TableCell><TableCell>Type</TableCell>
              <TableCell>{head('status', 'Status')}</TableCell><TableCell align="right">{head('latest_score', 'Score')}</TableCell><TableCell>{head('modified_date', 'Updated')}</TableCell>
            </TableRow></TableHead>
            <TableBody>
              {data?.items.map((a) => (
                <TableRow key={a.id} hover sx={{ cursor: 'pointer' }} onClick={() => nav(`/architectures/${a.id}`)}>
                  <TableCell><Stack direction="row" spacing={1} alignItems="center"><span>{a.name}</span>{a.is_demo && <DemoChip />}</Stack></TableCell>
                  <TableCell>{a.reference}</TableCell><TableCell>{a.domain}</TableCell><TableCell>{humanize(a.architecture_type)}</TableCell>
                  <TableCell><StatusChip status={a.status} /></TableCell><TableCell align="right">{a.latest_score ?? '–'}</TableCell><TableCell>{fmtDate(a.modified_date)}</TableCell>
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
