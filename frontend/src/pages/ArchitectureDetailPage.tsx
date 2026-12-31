import { CloudUpload, PlayArrow } from '@mui/icons-material';
import { Alert, Box, Button, Chip, Grid, List, ListItem, ListItemButton, ListItemText, Stack, Table, TableBody, TableCell, TableHead, TableRow, Typography } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/client';
import { useArchitecture } from '../api/hooks';
import { DemoChip, ErrorAlert, Loading, PageHeader, ScoreGauge, Section, StatusChip, fmtDate, humanize } from '../components/common';

async function downloadDocument(architectureId: string, documentId: string, name: string) {
  const { data } = await api.get<Blob>(`/architectures/${architectureId}/documents/${documentId}/content`, { responseType: 'blob' });
  const url = URL.createObjectURL(data);
  const link = document.createElement('a');
  link.href = url;
  link.download = name;
  link.click();
  URL.revokeObjectURL(url);
}
import { useAuth } from '../store/auth';
import { DocumentUpload } from './SubmitArchitecturePage';

export default function ArchitectureDetailPage() {
  const { id } = useParams();
  const { data: a, isLoading, error } = useArchitecture(id);
  const [actionError, setActionError] = useState<unknown>(null);
  const [starting, setStarting] = useState(false);
  const qc = useQueryClient();
  const nav = useNavigate();
  const can = useAuth((s) => s.can);
  if (isLoading) return <Loading />;
  if (!a) return <ErrorAlert error={error} />;
  const clean = a.documents.filter((d) => d.malware_scan_status === 'clean');

  async function evaluate() {
    setStarting(true);
    try {
      const { data } = await api.post(`/architectures/${id}/evaluations`, { idempotency_key: crypto.randomUUID() });
      qc.invalidateQueries({ queryKey: ['architecture', id] });
      nav(`/evaluations/${data.id}`);
    } catch (e) {
      setActionError(e);
    } finally {
      setStarting(false);
    }
  }

  return (
    <Box>
      <PageHeader title={a.name} subtitle={`${a.reference} · ${humanize(a.architecture_type)} · ${a.domain} · ${a.environment}`}
        actions={can('evaluation:run') && (
          <Stack spacing={0.5} sx={{ alignItems: 'flex-end' }}>
            <Button variant="contained" size="large" startIcon={<PlayArrow />} disabled={!clean.length || starting || a.status === 'evaluating'} onClick={evaluate}>
              {a.status === 'evaluating' ? 'Evaluating…' : 'Evaluate architecture'}
            </Button>
            {!clean.length && <Typography variant="caption" color="text.secondary">Upload a clean diagram to enable evaluation.</Typography>}
          </Stack>
        )} />
      {a.is_demo && <Alert severity="warning" sx={{ mb: 2 }}>DEMO architecture: a fictional sample seeded for local runs.</Alert>}
      <ErrorAlert error={actionError} />
      <Grid container spacing={2}>
        <Grid size={{ xs: 12, md: 4 }}>
          <Section title="Summary">
            <Stack alignItems="center" sx={{ mb: 2 }}><ScoreGauge score={a.latest_score} label="Latest score" /></Stack>
            <Stack direction="row" spacing={1} justifyContent="center" sx={{ mb: 2 }}><StatusChip status={a.status} />{a.is_demo && <DemoChip />}</Stack>
            {[['Business owner', a.business_owner], ['Solution architect', a.solution_architect], ['Application', a.application], ['Template', a.template_name ?? 'Auto-selected by architecture type'], ['Document version', a.document_version]].map(([k, v]) => (
              <Stack key={k} direction="row" justifyContent="space-between" sx={{ py: 0.5 }}><Typography variant="body2" color="text.secondary">{k}</Typography><Typography variant="body2">{v || '–'}</Typography></Stack>
            ))}
            <Typography variant="body2" sx={{ mt: 2 }}>{a.description}</Typography>
            <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.5, mt: 1 }}>{a.technology_stack.map((t) => <Chip key={t} size="small" label={t} />)}</Stack>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 8 }}>
          <Stack spacing={2}>
            <Section title="Diagrams and documents" action={<CloudUpload color="action" />}>
              <Table size="small" aria-label="Documents">
                <TableHead><TableRow><TableCell>File</TableCell><TableCell>Format</TableCell><TableCell align="right">Size</TableCell><TableCell>Version</TableCell><TableCell>Malware scan</TableCell><TableCell>Uploaded</TableCell><TableCell /></TableRow></TableHead>
                <TableBody>
                  {a.documents.map((d) => (
                    <TableRow key={d.id}>
                      <TableCell>{d.file_name}</TableCell><TableCell>{d.file_format}</TableCell><TableCell align="right">{(d.size_bytes / 1024).toFixed(1)} KB</TableCell>
                      <TableCell>{d.version}</TableCell><TableCell><StatusChip status={d.malware_scan_status} /></TableCell><TableCell>{fmtDate(d.uploaded_at)}</TableCell>
                      <TableCell>
                        {d.malware_scan_status === 'clean' && <Button size="small" onClick={() => downloadDocument(a.id, d.id, d.file_name)}>Download</Button>}
                        {can('architecture:write') && (
                          <Button size="small" color="error" onClick={async () => {
                            if (!window.confirm(`Delete ${d.file_name}? Evaluations already run keep their results.`)) return;
                            try { await api.delete(`/architectures/${a.id}/documents/${d.id}`); setActionError(null); qc.invalidateQueries({ queryKey: ['architecture', id] }); } catch (e) { setActionError(e); }
                          }}>Delete</Button>
                        )}
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
              {can('architecture:write') && <Box sx={{ mt: 2 }}><DocumentUpload architectureId={a.id} onUploaded={() => qc.invalidateQueries({ queryKey: ['architecture', id] })} /></Box>}
            </Section>
            <Section title="Evaluation history">
              <List dense>
                {a.evaluations?.map((e) => (
                  <ListItemButton key={e.id} onClick={() => nav(`/evaluations/${e.id}`)} sx={{ borderRadius: 2 }}>
                    <ListItemText primary={`${e.reference} · score ${e.overall_score ?? '–'}`} secondary={fmtDate(e.created_date)} />
                    <Stack direction="row" spacing={1}><StatusChip status={e.outcome} /><StatusChip status={e.status} /></Stack>
                  </ListItemButton>
                ))}
                {!a.evaluations?.length && <ListItem><ListItemText primary="Not evaluated yet." /></ListItem>}
              </List>
            </Section>
            <Section title="Upload and change history">
              <List dense>
                {a.history?.map((h) => (
                  <ListItem key={h.id} disableGutters><ListItemText primary={`${h.action} by ${h.actor}`} secondary={`${fmtDate(h.timestamp)}${h.details?.file_name ? ` · ${h.details.file_name} · scan ${h.details.scan}` : ''}`} /></ListItem>
                ))}
              </List>
            </Section>
          </Stack>
        </Grid>
      </Grid>
    </Box>
  );
}
