import { Add, ExpandMore } from '@mui/icons-material';
import {
  Accordion, AccordionDetails, AccordionSummary, Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Grid, MenuItem, Stack, TextField, Typography,
} from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { api } from '../api/client';
import { useTemplates } from '../api/hooks';
import type { Template, TemplateVersion } from '../api/types';
import { ErrorAlert, Loading, PageHeader, humanize } from '../components/common';
import { useAuth } from '../store/auth';
import { formatItem } from '../utils/format';
import { ARCH_TYPES } from './ArchitecturesPage';

const STATE_COLOR = { current: 'success', effective: 'primary', scheduled: 'info', expired: 'default' } as const;

const List = ({ title, items }: { title: string; items: unknown[] | null | undefined }) => (
  <Box sx={{ mb: 1.5 }}>
    <Typography variant="subtitle2" color="text.secondary">{title}</Typography>
    <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.75, mt: 0.5 }}>
      {items?.length ? items.map((i, n) => <Chip key={n} size="small" label={formatItem(i)} />) : <Typography variant="body2">–</Typography>}
    </Stack>
  </Box>
);

const lines = (s: string) => s.split(/[\n,]/).map((x) => x.trim()).filter(Boolean);

function VersionDetail({ v }: { v: TemplateVersion }) {
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 6 }}>
        <List title="Mandatory sections" items={v.mandatory_sections} />
        <List title="Mandatory views" items={v.mandatory_views} />
        <List title="Required metadata" items={v.required_metadata} />
        <List title="Required components" items={v.required_components} />
      </Grid>
      <Grid size={{ xs: 12, md: 6 }}>
        <List title="Expected relationships" items={v.expected_relationships} />
        <List title="Applicable standards" items={v.applicable_standards} />
        <List title="Validation rules" items={v.validation_rules} />
        <List title="Scoring weights" items={Object.entries(v.scoring_weights ?? {}).map(([k, w]) => `${humanize(k)} ${Math.round(w * 100)}%`)} />
      </Grid>
    </Grid>
  );
}

export default function TemplatesPage() {
  const { data, isLoading, error } = useTemplates();
  const can = useAuth((s) => s.can)('template:manage');
  const [creating, setCreating] = useState(false);
  const [versionFor, setVersionFor] = useState<Template | null>(null);
  return (
    <Box>
      <PageHeader
        title="Architecture templates"
        subtitle="Versioned templates that define mandatory sections, views, components and scoring weights"
        actions={can && <Button variant="contained" startIcon={<Add />} onClick={() => setCreating(true)}>New template</Button>}
      />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      {data && !data.length && <Alert severity="info">No templates yet.</Alert>}
      {data?.map((t) => {
        const current = t.versions.find((x) => x.id === t.current_version_id);
        return (
          <Accordion key={t.id} disableGutters>
            <AccordionSummary expandIcon={<ExpandMore />}>
              <Stack direction="row" spacing={2} alignItems="center" sx={{ width: '100%', flexWrap: 'wrap' }}>
                <Typography fontWeight={700}>{t.name}</Typography>
                <Chip size="small" label={t.code} />
                <Chip size="small" variant="outlined" label={humanize(t.architecture_type)} />
                {t.current_version ? <Chip size="small" color="success" label={`Current v${t.current_version}`} /> : <Chip size="small" color="warning" label="No effective version" />}
                {t.versions.filter((x) => x.state === 'scheduled').map((x) => <Chip key={x.id} size="small" color="info" label={`v${x.version} scheduled ${x.effective_from}`} />)}
              </Stack>
            </AccordionSummary>
            <AccordionDetails>
              {t.description && <Typography variant="body2" color="text.secondary" sx={{ mb: 2 }}>{t.description}</Typography>}
              {!current && <Alert severity="warning" sx={{ mb: 2 }}>This template has no version effective today, so evaluations cannot assess template compliance against it.</Alert>}
              {current && <VersionDetail v={current} />}
              <Typography variant="subtitle2" sx={{ mt: 2 }}>Version history</Typography>
              {t.versions.map((x) => (
                <Stack key={x.id} direction="row" spacing={1} alignItems="center" sx={{ my: 0.5 }}>
                  <Chip size="small" color={STATE_COLOR[x.state ?? 'effective']} label={`v${x.version} · ${x.state ?? ''}`} />
                  <Typography variant="body2">Effective {x.effective_from}{x.effective_to ? ` to ${x.effective_to}` : ' (open-ended)'}</Typography>
                </Stack>
              ))}
              {can && <Button sx={{ mt: 1 }} startIcon={<Add />} onClick={() => setVersionFor(t)}>New version</Button>}
            </AccordionDetails>
          </Accordion>
        );
      })}
      {creating && <CreateTemplateDialog onClose={() => setCreating(false)} />}
      {versionFor && <VersionDialog key={versionFor.id} template={versionFor} onClose={() => setVersionFor(null)} />}
    </Box>
  );
}

function CreateTemplateDialog({ onClose }: { onClose: () => void }) {
  const qc = useQueryClient();
  const [form, setForm] = useState({ code: '', name: '', architecture_type: 'solution', description: '' });
  const [error, setError] = useState<unknown>(null);
  const valid = /^[A-Z0-9_]{3,60}$/.test(form.code) && form.name.trim().length >= 3;
  async function submit() {
    try {
      await api.post('/templates', form);
      await qc.invalidateQueries({ queryKey: ['templates'] });
      onClose();
    } catch (e) {
      setError(e);
    }
  }
  return (
    <Dialog open onClose={onClose} fullWidth>
      <DialogTitle>New architecture template</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <TextField label="Code" helperText="Upper case letters, digits and _, e.g. SOLUTION_STD" value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value.toUpperCase() })} />
          <TextField label="Name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          <TextField select label="Architecture type" value={form.architecture_type} onChange={(e) => setForm({ ...form, architecture_type: e.target.value })}>
            {ARCH_TYPES.map((x) => <MenuItem key={x} value={x}>{humanize(x)}</MenuItem>)}
          </TextField>
          <TextField label="Description" multiline minRows={2} value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          <Alert severity="info">Add a version next: a template without an effective version is not used for scoring.</Alert>
        </Stack>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={!valid} onClick={submit}>Create</Button></DialogActions>
    </Dialog>
  );
}

function VersionDialog({ template, onClose }: { template: Template; onClose: () => void }) {
  const qc = useQueryClient();
  const base = template.versions.find((x) => x.id === template.current_version_id) ?? template.versions[template.versions.length - 1];
  const [form, setForm] = useState({
    version: '',
    effective_from: new Date().toISOString().slice(0, 10),
    effective_to: '',
    mandatory_sections: (base?.mandatory_sections ?? []).join('\n'),
    required_metadata: (base?.required_metadata ?? []).join('\n'),
    applicable_standards: (base?.applicable_standards ?? []).join('\n'),
    validation_rules: (base?.validation_rules ?? []).join('\n'),
  });
  const [error, setError] = useState<unknown>(null);
  const rangeOk = !form.effective_to || form.effective_to >= form.effective_from;
  async function submit() {
    try {
      await api.post(`/templates/${template.id}/versions`, {
        version: form.version,
        effective_from: form.effective_from,
        effective_to: form.effective_to || null,
        mandatory_sections: lines(form.mandatory_sections),
        mandatory_views: base?.mandatory_views ?? [],
        required_metadata: lines(form.required_metadata),
        required_components: base?.required_components ?? [],
        expected_relationships: base?.expected_relationships ?? [],
        applicable_standards: lines(form.applicable_standards),
        validation_rules: lines(form.validation_rules),
        scoring_weights: base?.scoring_weights ?? {},
      });
      await qc.invalidateQueries({ queryKey: ['templates'] });
      onClose();
    } catch (e) {
      setError(e);
    }
  }
  const field = (k: keyof typeof form, label: string) => (
    <TextField label={label} multiline minRows={2} helperText="One per line" value={form[k]} onChange={(e) => setForm({ ...form, [k]: e.target.value })} />
  );
  return (
    <Dialog open onClose={onClose} fullWidth maxWidth="md">
      <DialogTitle>New version of {template.name}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        <Stack spacing={2} sx={{ mt: 1 }}>
          <Stack direction="row" spacing={2}>
            <TextField label="Version (e.g. 1.2)" value={form.version} onChange={(e) => setForm({ ...form, version: e.target.value })} />
            <TextField type="date" label="Effective from" value={form.effective_from} onChange={(e) => setForm({ ...form, effective_from: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
            <TextField type="date" label="Effective to (optional)" value={form.effective_to} error={!rangeOk} helperText={rangeOk ? ' ' : 'Must be on or after the start date'}
              onChange={(e) => setForm({ ...form, effective_to: e.target.value })} slotProps={{ inputLabel: { shrink: true } }} />
          </Stack>
          {field('mandatory_sections', 'Mandatory sections')}
          {field('required_metadata', 'Required metadata')}
          {field('applicable_standards', 'Applicable standards (IDs, e.g. SEC-001)')}
          {field('validation_rules', 'Validation rules')}
          <Typography variant="caption" color="text.secondary">Views, components, relationships and scoring weights are copied from the current version. An open-ended earlier version is closed the day before this one starts.</Typography>
        </Stack>
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" disabled={!/^\d+\.\d+$/.test(form.version) || !rangeOk} onClick={submit}>Add version</Button></DialogActions>
    </Dialog>
  );
}
