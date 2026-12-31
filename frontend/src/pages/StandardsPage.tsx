import { UploadFile } from '@mui/icons-material';
import { Box, Button, Card, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Drawer, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { api } from '../api/client';
import { useStandard, useStandards } from '../api/hooks';
import { DemoChip, ErrorAlert, Loading, PageHeader, SeverityChip, StatusChip, humanize } from '../components/common';
import { useAuth } from '../store/auth';

const DOMAINS = ['security', 'cloud', 'integration', 'data', 'nfr', 'devops', 'cost', 'template', 'ai', 'regulatory'];

export default function StandardsPage() {
  const [domain, setDomain] = useState('');
  const [selected, setSelected] = useState<string | undefined>();
  const [upload, setUpload] = useState<string | null>(null);
  const { data, isLoading, error } = useStandards(domain || undefined);
  const { data: detail } = useStandard(selected);
  const can = useAuth((s) => s.can);
  return (
    <Box>
      <PageHeader title="Standards knowledge base" subtitle="Versioned enterprise standards. Approved, effective versions are indexed for RAG retrieval."
        actions={<TextField select size="small" label="Domain" value={domain} onChange={(e) => setDomain(e.target.value)} sx={{ minWidth: 160 }}>
          <MenuItem value="">All</MenuItem>{DOMAINS.map((d) => <MenuItem key={d} value={d}>{humanize(d)}</MenuItem>)}
        </TextField>} />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Card>
        <Table aria-label="Standards">
          <TableHead><TableRow><TableCell>ID</TableCell><TableCell>Name</TableCell><TableCell>Domain</TableCell><TableCell>Severity</TableCell><TableCell>Version</TableCell><TableCell>Effective</TableCell><TableCell>Status</TableCell><TableCell /></TableRow></TableHead>
          <TableBody>
            {data?.map((s) => (
              <TableRow key={s.id} hover sx={{ cursor: 'pointer' }} onClick={() => setSelected(s.id)}>
                <TableCell><Stack direction="row" spacing={1} alignItems="center"><code>{s.standard_id}</code>{s.is_demo && <DemoChip />}</Stack></TableCell>
                <TableCell>{s.name}</TableCell><TableCell>{humanize(s.domain)}</TableCell><TableCell><SeverityChip severity={s.severity} /></TableCell>
                <TableCell>v{s.version}</TableCell><TableCell>{s.effective_date}</TableCell><TableCell><StatusChip status={s.approval_status} /></TableCell>
                <TableCell onClick={(e) => e.stopPropagation()}>{can('standard:manage') && <Button size="small" startIcon={<UploadFile />} onClick={() => setUpload(s.id)}>New version</Button>}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Card>
      <Drawer anchor="right" open={!!selected} onClose={() => setSelected(undefined)} PaperProps={{ sx: { width: { xs: '100%', md: 640 }, p: 3 } }}>
        {detail && (
          <Box>
            <Typography variant="h5">{detail.standard_id} · {detail.name}</Typography>
            <Stack direction="row" spacing={1} sx={{ my: 1 }}><SeverityChip severity={detail.severity} /><Chip size="small" label={detail.classification} /><Chip size="small" label={`Owner: ${detail.owner ?? '–'}`} /></Stack>
            <Typography variant="subtitle2" sx={{ mt: 2 }}>Versions</Typography>
            {detail.versions.map((v) => <Typography key={v.id} variant="body2">v{v.version} · {v.effective_date} · {v.approval_status} · {v.chunk_count} indexed chunks{v.source_file_name ? ` · ${v.source_file_name}` : ''}</Typography>)}
            <Typography variant="subtitle2" sx={{ mt: 2 }}>Current content</Typography>
            <Box component="pre" sx={{ whiteSpace: 'pre-wrap', bgcolor: 'action.hover', p: 2, borderRadius: 2, fontSize: 13 }}>{detail.content}</Box>
          </Box>
        )}
      </Drawer>
      <UploadDialog standardId={upload} onClose={() => setUpload(null)} />
    </Box>
  );
}

function UploadDialog({ standardId, onClose }: { standardId: string | null; onClose: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [version, setVersion] = useState('');
  const [effective, setEffective] = useState(new Date().toISOString().slice(0, 10));
  const [status, setStatus] = useState('approved');
  const [error, setError] = useState<unknown>(null);
  const qc = useQueryClient();
  async function submit() {
    const fd = new FormData();
    fd.append('file', file!);
    fd.append('version', version);
    fd.append('effective_date', effective);
    fd.append('approval_status', status);
    try {
      await api.post(`/standards/${standardId}/documents`, fd);
      qc.invalidateQueries({ queryKey: ['standards'] });
      qc.invalidateQueries({ queryKey: ['standard', standardId] });
      onClose();
    } catch (e) {
      setError(e);
    }
  }
  return (
    <Dialog open={!!standardId} onClose={onClose} fullWidth>
      <DialogTitle>Upload a new standard version</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Button variant="outlined" component="label">{file ? file.name : 'Choose PDF, DOCX, PPTX, Markdown, HTML or TXT'}
            <input hidden type="file" accept=".pdf,.docx,.pptx,.md,.txt,.html" onChange={(e) => setFile(e.target.files?.[0] ?? null)} />
          </Button>
          <TextField label="Version (e.g. 2.1)" value={version} onChange={(e) => setVersion(e.target.value)} />
          <TextField type="date" label="Effective date" value={effective} onChange={(e) => setEffective(e.target.value)} slotProps={{ inputLabel: { shrink: true } }} />
          <TextField select label="Approval status" value={status} onChange={(e) => setStatus(e.target.value)}>
            {['draft', 'approved', 'retired'].map((s) => <MenuItem key={s} value={s}>{s}</MenuItem>)}
          </TextField>
        </Stack>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={!file || !/^\d+\.\d+$/.test(version)} onClick={submit}>Upload and index</Button></DialogActions>
    </Dialog>
  );
}
