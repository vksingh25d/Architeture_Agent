import { Fragment } from 'react';
import { zodResolver } from '@hookform/resolvers/zod';
import { CheckCircle, Error as ErrorIcon, HourglassEmpty, Replay, SkipNext, Sync } from '@mui/icons-material';
import { Alert, Box, Button, Chip, Dialog, DialogActions, DialogContent, DialogTitle, Divider, Drawer, Grid, LinearProgress, List, ListItem, ListItemIcon, ListItemText, MenuItem, Stack, Tab, Table, TableBody, TableCell, TableHead, TablePagination, TableRow, Tabs, TextField, Typography } from '@mui/material';
import { useQueryClient } from '@tanstack/react-query';
import { useState, type ReactElement } from 'react';
import { Controller, useForm } from 'react-hook-form';
import { useParams, useSearchParams } from 'react-router-dom';
import { Bar, BarChart, CartesianGrid, Cell, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { z } from 'zod';
import { api, errorMessage } from '../api/client';
import { useApiMutation, useArchitecture, useEvaluation, useFinding, useFindings } from '../api/hooks';
import type { Evaluation } from '../api/types';
import ArchitectureGraph from '../components/ArchitectureGraph';
import { formatItem } from '../utils/format';
import { DemoChip, ErrorAlert, Loading, PageHeader, ScoreGauge, Section, SeverityChip, StatusChip, fmtDate, humanize } from '../components/common';
import { useAuth } from '../store/auth';
import { statusColor } from '../theme';
import { ReportButtons } from './ReportsPage';

const TABS = ['overview', 'findings', 'agents', 'model', 'decision'] as const;
const AGENT_ICON: Record<string, ReactElement> = { completed: <CheckCircle color="success" />, failed: <ErrorIcon color="error" />, running: <Sync color="info" />, skipped: <SkipNext color="disabled" />, pending: <HourglassEmpty color="disabled" /> };

export default function EvaluationPage() {
  const { id } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = (params.get('tab') as (typeof TABS)[number]) ?? 'overview';
  const { data: ev, isLoading, error } = useEvaluation(id, true);
  const qc = useQueryClient();
  const [actionError, setActionError] = useState<unknown>(null);
  const can = useAuth((s) => s.can);
  if (isLoading) return <Loading />;
  if (!ev) return <ErrorAlert error={error} />;
  const live = ['queued', 'running'].includes(ev.status);

  async function act(path: string) {
    try { await api.post(path); qc.invalidateQueries({ queryKey: ['evaluation', id] }); } catch (e) { setActionError(e); }
  }

  return (
    <Box>
      <PageHeader title={ev.architecture_name} subtitle={`${ev.reference} · started ${fmtDate(ev.started_at)} by ${ev.created_by}`}
        actions={<>
          {ev.is_demo && <DemoChip />}
          {ev.status === 'completed' && <ReportButtons evaluationId={ev.id} name={ev.reference} />}
          {['failed', 'cancelled'].includes(ev.status) && can('evaluation:run') && <Button startIcon={<Replay />} variant="contained" onClick={() => act(`/evaluations/${ev.id}/retry`)}>Retry</Button>}
          {live && can('evaluation:run') && <Button color="error" onClick={() => act(`/evaluations/${ev.id}/cancel`)}>Cancel</Button>}
        </>} />
      <ErrorAlert error={actionError} />
      {live && <Progress ev={ev} />}
      {ev.status === 'cancelled' && <Alert severity="warning" sx={{ mb: 2 }}>This evaluation was cancelled before it finished, so it has no score. Retry to run it again.</Alert>}
      {ev.superseded_by && <Alert severity="info" sx={{ mb: 2 }}>A newer evaluation of this architecture exists; ARB decisions apply to the latest run only. <a href={`/evaluations/${ev.superseded_by_id ?? ev.superseded_by}`}>Open the latest run</a></Alert>}
      {(ev.approvals ?? []).map((a) => (
        <Alert key={a.id} severity={a.decision.startsWith('approved') ? 'success' : a.decision === 'rejected' ? 'error' : 'info'} sx={{ mb: 2 }}>
          <b>ARB decision: {humanize(a.decision)}</b> by {a.decided_by}{a.decided_at ? ` on ${a.decided_at.slice(0, 10)}` : ''}. {a.comments}
          {a.conditions?.length > 0 && <Box component="ul" sx={{ m: 0, pl: 2 }}>{a.conditions.map((c, i) => <li key={i}>Condition: {c}</li>)}</Box>}
        </Alert>
      ))}
      {ev.status === 'failed' && <Alert severity="error" sx={{ mb: 2 }}>Evaluation failed after {ev.attempt} attempt(s): {ev.error_message}</Alert>}
      {ev.status === 'completed' && (
        <>
          <Stack direction={{ xs: 'column', md: 'row' }} spacing={3} alignItems="center" sx={{ mb: 2 }}>
            <ScoreGauge score={ev.overall_score} size={140} label="Overall" />
            <Box sx={{ flex: 1 }}>
              <Stack direction="row" spacing={1} sx={{ mb: 1 }}><StatusChip status={ev.outcome} /><StatusChip status={ev.status} /></Stack>
              <Typography>{ev.scoring_explanation?.summary}</Typography>
              {(ev.open_blocking_findings?.length ?? 0) > 0 && (
                <Alert severity="error" sx={{ mt: 1 }}>Automatic approval blocked: mandatory critical controls failed ({ev.open_blocking_findings?.join(', ')}). An ARB reviewer must decide after a waiver or a fix.</Alert>
              )}
            </Box>
            <Stack spacing={0.5} sx={{ minWidth: 200 }}>
              {Object.entries(ev.scoring_explanation?.risk_counts ?? {}).map(([k, v]) => <Stack key={k} direction="row" justifyContent="space-between"><SeverityChip severity={k} /><Typography fontWeight={700}>{v}</Typography></Stack>)}
              <Typography variant="caption" color="text.secondary">{ev.duration_seconds?.toFixed(2)}s · {ev.total_input_tokens + ev.total_output_tokens} tokens · ${ev.estimated_cost_usd.toFixed(4)}</Typography>
            </Stack>
          </Stack>
          <Tabs value={tab} onChange={(_, v) => setParams({ tab: v })} variant="scrollable" sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
            {TABS.map((t) => <Tab key={t} value={t} label={t === 'model' ? 'Architecture model' : t === 'decision' ? 'ARB decision' : humanize(t)} />)}
          </Tabs>
          {tab === 'overview' && <Overview ev={ev} />}
          {tab === 'findings' && <Findings ev={ev} />}
          {tab === 'agents' && <Agents ev={ev} />}
          {tab === 'model' && <Model ev={ev} />}
          {tab === 'decision' && <Decision ev={ev} />}
        </>
      )}
    </Box>
  );
}

function Progress({ ev }: { ev: Evaluation }) {
  return (
    <Section title={`Evaluation in progress · ${humanize(ev.stage)}`}>
      <LinearProgress variant="determinate" value={ev.progress} sx={{ height: 10, borderRadius: 5, mb: 2 }} aria-label="Evaluation progress" />
      <List dense>
        {(ev.agent_executions ?? []).map((x) => (
          <ListItem key={x.id}><ListItemIcon>{AGENT_ICON[x.status] ?? <HourglassEmpty />}</ListItemIcon><ListItemText primary={x.agent_name} secondary={x.summary ?? humanize(x.status)} /></ListItem>
        ))}
      </List>
    </Section>
  );
}

function Overview({ ev }: { ev: Evaluation }) {
  const scores = (ev.scores ?? []).map((s) => ({ ...s, label: humanize(s.domain) }));
  return (
    <Grid container spacing={2}>
      <Grid size={{ xs: 12, md: 6 }}>
        <Section title="Domain scores">
          <ResponsiveContainer width="100%" height={300}>
            <BarChart data={scores.map((s) => ({ ...s, label: s.status === 'not_assessed' ? `${s.label} (n/a)` : s.label }))} layout="vertical" margin={{ left: 30 }}>
              <CartesianGrid strokeDasharray="3 3" /><XAxis type="number" domain={[0, 100]} /><YAxis type="category" dataKey="label" width={110} /><Tooltip formatter={(v, _n, item) => (item?.payload?.status === 'not_assessed' ? '–' : v)} />
              <Bar dataKey="score" name="Score">{scores.map((s) => <Cell key={s.domain} fill={statusColor[s.status] ?? '#4f46e5'} />)}</Bar>
            </BarChart>
          </ResponsiveContainer>
        </Section>
      </Grid>
      <Grid size={{ xs: 12, md: 6 }}>
        <Section title="Coverage and confidence">
          <ResponsiveContainer width="100%" height={300}>
            <RadarChart data={scores.map((s) => ({ ...s, label: s.status === 'not_assessed' ? `${s.label} (n/a)` : s.label, coverage: s.evidence_coverage == null ? null : Math.round(s.evidence_coverage * 100), confidence: s.agent_confidence == null ? null : Math.round(s.agent_confidence * 100) }))}>
              <PolarGrid /><PolarAngleAxis dataKey="label" /><PolarRadiusAxis domain={[0, 100]} />
              <Radar dataKey="coverage" name="Evidence coverage %" stroke="#06b6d4" fill="#06b6d4" fillOpacity={0.35} />
              <Radar dataKey="confidence" name="Agent confidence %" stroke="#7c3aed" fill="#7c3aed" fillOpacity={0.25} /><Tooltip filterNull={false} formatter={(v) => (v == null ? '–' : `${v}%`)} />
            </RadarChart>
          </ResponsiveContainer>
        </Section>
      </Grid>
      <Grid size={12}>
        <Section title="How the score was calculated">
          <Table size="small" aria-label="Score breakdown">
            <TableHead><TableRow><TableCell>Domain</TableCell><TableCell align="right">Weight</TableCell><TableCell align="right">Score</TableCell><TableCell align="right">Weighted</TableCell><TableCell align="right">Passed</TableCell><TableCell>Status</TableCell><TableCell>Explanation</TableCell></TableRow></TableHead>
            <TableBody>
              {scores.map((s) => (
                <TableRow key={s.domain}><TableCell>{s.label}</TableCell><TableCell align="right">{Math.round(s.weight * 100)}%</TableCell><TableCell align="right">{s.status === 'not_assessed' ? '–' : s.score}</TableCell>
                  <TableCell align="right">{s.status === 'not_assessed' ? '–' : s.weighted_score.toFixed(1)}</TableCell><TableCell align="right">{s.status === 'not_assessed' ? '–' : `${s.controls_passed}/${s.controls_evaluated}`}</TableCell><TableCell><StatusChip status={s.status} /></TableCell><TableCell>{s.explanation}</TableCell></TableRow>
              ))}
            </TableBody>
          </Table>
          <Box component="ul" sx={{ mt: 2, mb: 0 }}>{ev.scoring_explanation?.lines?.map((l) => <li key={l}><Typography variant="body2">{l}</Typography></li>)}</Box>
          {(ev.scoring_explanation?.manifest?.standards?.length ?? 0) > 0 && (
            <Box sx={{ mt: 2 }}>
              <Typography variant="subtitle2">Standards applied</Typography>
              {ev.scoring_explanation?.manifest?.standards?.map((s) => (
                <Typography key={s.standard_id} variant="body2" color="text.secondary">{s.standard_id}{s.version ? ` v${s.version}` : ''}{s.name ? ` · ${s.name}` : ''}: {s.status}</Typography>
              ))}
            </Box>
          )}
        </Section>
      </Grid>
      {ev.supervisor_plan && (
        <Grid size={12}>
          <Section title="Supervisor plan">
            <Typography variant="body2" sx={{ mb: 1 }}>{ev.supervisor_plan.rationale}</Typography>
            <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1 }}>
              {(ev.supervisor_plan.agents ?? []).map((a: string) => <Chip key={a} color="primary" label={a} />)}
              {Object.entries(ev.supervisor_plan.skipped ?? {}).map(([a, why]) => <Chip key={a} variant="outlined" label={`${a} skipped: ${why}`} />)}
            </Stack>
          </Section>
        </Grid>
      )}
    </Grid>
  );
}

function Findings({ ev }: { ev: Evaluation }) {
  const [page, setPage] = useState(0);
  const [filters, setFilters] = useState({ severity: '', domain: '', evaluation_status: '', method: '' });
  const [selected, setSelected] = useState<string | undefined>();
  const { data, isLoading, error } = useFindings(ev.id, { page: page + 1, page_size: 25, ...filters });
  const set = (k: keyof typeof filters) => (e: React.ChangeEvent<HTMLInputElement>) => { setFilters({ ...filters, [k]: e.target.value }); setPage(0); };
  const opts: Record<keyof typeof filters, string[]> = {
    severity: ['critical', 'high', 'medium', 'low', 'informational'], domain: [...new Set([...(ev.scores ?? []).map((s) => s.domain), 'template', 'cloud', 'security', 'integration', 'data', 'nfr', 'devops', 'cost'])],
    evaluation_status: ['compliant', 'partially_compliant', 'non_compliant', 'insufficient_evidence', 'requires_review', 'not_applicable'], method: ['rule', 'graph', 'rag', 'template'],
  };
  return (
    <Box>
      <Stack direction={{ xs: 'column', md: 'row' }} spacing={2} sx={{ mb: 2 }}>
        {(Object.keys(filters) as (keyof typeof filters)[]).map((k) => (
          <TextField key={k} select fullWidth size="small" label={humanize(k)} value={filters[k]} onChange={set(k)}>
            <MenuItem value="">All</MenuItem>{opts[k].map((o) => <MenuItem key={o} value={o}>{humanize(o)}</MenuItem>)}
          </TextField>
        ))}
      </Stack>
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      <Table size="small" aria-label="Findings">
        <TableHead><TableRow><TableCell>ID</TableCell><TableCell>Finding</TableCell><TableCell>Severity</TableCell><TableCell>Status</TableCell><TableCell>Domain</TableCell><TableCell>Method</TableCell><TableCell align="right">Confidence</TableCell><TableCell>Remediation</TableCell></TableRow></TableHead>
        <TableBody>
          {data?.items.map((f) => (
            <TableRow key={f.id} hover sx={{ cursor: 'pointer' }} onClick={() => setSelected(f.id)}>
              <TableCell><code title={f.finding_ref}>{f.finding_ref.split('-').slice(-2).join('-')}</code></TableCell>
              <TableCell><Typography variant="body2" fontWeight={600}>{f.title}</Typography>{f.is_mandatory && <Chip size="small" color="error" variant="outlined" label="Mandatory" sx={{ mt: 0.5 }} />}</TableCell>
              <TableCell><SeverityChip severity={f.severity} /></TableCell><TableCell><StatusChip status={f.evaluation_status} /></TableCell><TableCell>{humanize(f.domain)}</TableCell>
              <TableCell>{f.evaluation_method}</TableCell><TableCell align="right">{Math.round(f.confidence * 100)}%</TableCell><TableCell>{humanize(f.remediation_status)}{f.review_decision && <Chip size="small" variant="outlined" sx={{ ml: 0.5 }} label={`Reviewed: ${humanize(f.review_decision)}`} />}</TableCell>
            </TableRow>
          ))}
        {data && !data.items.length && <TableRow><TableCell colSpan={8}><Typography variant="body2" color="text.secondary">No findings match these filters.</Typography></TableCell></TableRow>}
        </TableBody>
      </Table>
      <TablePagination component="div" count={data?.total ?? 0} page={page} rowsPerPage={25} rowsPerPageOptions={[25]} onPageChange={(_, p) => setPage(p)} />
      <FindingDrawer key={selected ?? 'none'} id={selected} model={ev.canonical_model} locked={ev.locked_reason} onClose={() => setSelected(undefined)} />
    </Box>
  );
}

function FindingDrawer({ id, model, locked, onClose }: { id?: string; model?: Evaluation['canonical_model']; locked?: string | null; onClose: () => void }) {
  const { data: f } = useFinding(id);
  const can = useAuth((s) => s.can);
  const [comment, setComment] = useState('');
  const [waiver, setWaiver] = useState(false);
  const [changes, setChanges] = useState({ severity: '', evaluation_status: '', assigned_owner: '', remediation_status: '' });
  const changed = Object.fromEntries(Object.entries(changes).filter(([, v]) => v));
  const review = useApiMutation<{ decision: string }>('post', () => `/findings/${id}/review`, [['finding', id ?? ''], ['findings'], ['evaluation'], ['evaluations']], ({ decision }) => ({ decision, comment, ...(decision === 'modified' ? changed : {}) }));
  return (
    <Drawer anchor="right" open={!!id} onClose={onClose} PaperProps={{ sx: { width: { xs: '100%', md: 620 }, p: 3 } }}>
      {f && (
        <Box>
          <Typography variant="overline">{f.finding_ref} · {f.agent_name}</Typography>
          <Typography variant="h5" sx={{ mb: 1 }}>{f.title}</Typography>
          <Stack direction="row" spacing={1} sx={{ mb: 2, flexWrap: 'wrap', gap: 1 }}>
            <SeverityChip severity={f.severity} /><StatusChip status={f.evaluation_status} /><Chip size="small" label={f.evaluation_method} />
            {f.standard_id && <Chip size="small" label={f.standard_id} />}{f.rule_id && <Chip size="small" label={f.rule_id} />}
            <Chip size="small" variant="outlined" label={`confidence ${Math.round(f.confidence * 100)}%`} />
          </Stack>
          <Typography sx={{ mb: 2 }}>{f.description}</Typography>
          {f.component_keys.length > 0 && <Typography variant="body2" sx={{ mb: 2 }}>Affected components: {f.component_keys.map((k) => { const c = model?.components.find((x) => x.id === k); return c ? `${c.name} (${k})` : k; }).join(', ')}{f.diagram_reference ? ` · ${formatItem(f.diagram_reference)}` : ''}</Typography>}
          <Typography variant="h6">Recommendations</Typography>
          <List dense>{f.recommendations?.map((r, i) => <ListItem key={i}><ListItemText primary={r.text} secondary={`Priority ${r.priority} · effort ${r.effort}`} /></ListItem>)}</List>
          <Typography variant="h6">Evidence and citations</Typography>
          <List dense>{f.evidence?.map((e, i) => <ListItem key={i} alignItems="flex-start"><ListItemText primary={`${humanize(e.type)}: ${formatItem(e.reference)}`} secondary={[formatItem(e.excerpt), e.location && Object.keys(e.location).length ? formatItem(e.location) : null].filter(Boolean).join(' · ')} /></ListItem>)}</List>
          {f.waivers?.map((w) => <Alert key={w.id} severity="info" sx={{ mb: 1 }}>Waiver {w.status}: {w.reason} (expires {w.expiry_date})</Alert>)}
          <Divider sx={{ my: 2 }} />
          {f.review_decision && <Alert severity="success" sx={{ mb: 2 }}>Reviewed: {f.review_decision}. {f.architect_comment}</Alert>}
          {locked && <Alert severity="info" sx={{ mb: 2 }}>Read only: {locked}.</Alert>}
          {!locked && can('finding:review') && (
            <Box>
              <Typography variant="h6">Architect review</Typography>
              <ErrorAlert error={review.error} />
              <TextField fullWidth multiline minRows={2} label="Comment" value={comment} onChange={(e) => setComment(e.target.value)} sx={{ my: 1 }} />
              <Typography variant="caption" color="text.secondary">For a modified review, pick what changes:</Typography>
              <Stack direction="row" sx={{ my: 1, flexWrap: 'wrap', gap: 1 }}>
                {([['severity', 'Severity', ['critical', 'high', 'medium', 'low', 'informational']], ['evaluation_status', 'Status', ['compliant', 'partially_compliant', 'non_compliant', 'insufficient_evidence', 'requires_review', 'not_applicable']], ['remediation_status', 'Remediation', ['open', 'in_progress', 'resolved']]] as const).map(([k, label, opts]) => (
                  <TextField key={k} select size="small" label={label} value={changes[k]} onChange={(e) => setChanges({ ...changes, [k]: e.target.value })} sx={{ minWidth: 150 }}>
                    <MenuItem value="">Unchanged</MenuItem>{opts.map((o) => <MenuItem key={o} value={o}>{humanize(o)}</MenuItem>)}
                  </TextField>
                ))}
                <TextField size="small" label="Owner" value={changes.assigned_owner} onChange={(e) => setChanges({ ...changes, assigned_owner: e.target.value })} />
              </Stack>
              <Stack direction="row" spacing={1}>
                {['accepted', 'rejected', 'modified'].map((d) => <Button key={d} variant={d === 'accepted' ? 'contained' : 'outlined'} disabled={comment.length < 3 || review.isPending || (d === 'modified' && !Object.keys(changed).length)} onClick={() => review.mutate({ decision: d })}>{humanize(d)}</Button>)}
              </Stack>
            </Box>
          )}
          {!locked && can('waiver:request') && ['non_compliant', 'partially_compliant'].includes(f.evaluation_status) && (
            <Button sx={{ mt: 2 }} onClick={() => setWaiver(true)}>Request waiver</Button>
          )}
          <WaiverDialog open={waiver} findingId={f.id} subject={`${f.finding_ref}: ${f.title}`} onClose={() => setWaiver(false)} />
        </Box>
      )}
    </Drawer>
  );
}

const waiverSchema = z.object({
  reason: z.string().min(10, 'At least 10 characters'),
  owner: z.string().min(3, 'Required'),
  expiry_date: z.string().refine((d) => new Date(d) > new Date(), 'Must be in the future'),
  compensating_controls: z.string(),
});

function WaiverDialog({ open, findingId, subject, onClose }: { open: boolean; findingId: string; subject: string; onClose: () => void }) {
  const qc = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const { control, handleSubmit, formState: { errors } } = useForm<z.infer<typeof waiverSchema>>({
    resolver: zodResolver(waiverSchema), defaultValues: { reason: '', owner: '', expiry_date: '', compensating_controls: '' },
  });
  const submit = handleSubmit(async (v) => {
    try { await api.post('/waivers', { ...v, finding_id: findingId }); qc.invalidateQueries({ queryKey: ['finding', findingId] }); qc.invalidateQueries({ queryKey: ['evaluation'] }); onClose(); } catch (e) { setError(e); }
  });
  const f = (name: keyof z.infer<typeof waiverSchema>, label: string, extra: Record<string, unknown> = {}) => (
    <Controller name={name} control={control} render={({ field }) => <TextField {...field} {...extra} fullWidth label={label} error={!!errors[name]} helperText={errors[name]?.message} sx={{ mt: 2 }} />} />
  );
  return (
    <Dialog open={open} onClose={onClose} fullWidth>
      <DialogTitle>Request waiver for {subject}</DialogTitle>
      <DialogContent>
        <ErrorAlert error={error} />
        {f('reason', 'Business justification', { multiline: true, minRows: 3 })}
        {f('owner', 'Risk owner')}
        {f('expiry_date', 'Expiry date', { type: 'date', slotProps: { inputLabel: { shrink: true } } })}
        {f('compensating_controls', 'Compensating controls', { multiline: true, minRows: 2 })}
      </DialogContent>
      <DialogActions><Button onClick={onClose}>Cancel</Button><Button variant="contained" onClick={submit}>Submit request</Button></DialogActions>
    </Dialog>
  );
}

function Agents({ ev }: { ev: Evaluation }) {
  const [open, setOpen] = useState<string | null>(null);
  const { data } = useFindings(ev.id, { page: 1, page_size: 100 });
  const byAgent = (name: string) => (data?.items ?? []).filter((f) => f.agent_name === name);
  const execs = ev.agent_executions ?? [];
  const total = execs.reduce((n, x) => n + x.input_tokens + x.output_tokens, 0);
  return (
    <Table size="small" aria-label="Agent executions">
      <TableHead><TableRow><TableCell /><TableCell>Agent</TableCell><TableCell>Status</TableCell><TableCell align="right">Duration</TableCell><TableCell align="right">Confidence</TableCell><TableCell align="right">Tokens</TableCell><TableCell>LLM</TableCell><TableCell>Summary</TableCell></TableRow></TableHead>
      <TableBody>
        {execs.map((x) => {
          const fs = byAgent(x.agent_name);
          const review = fs.filter((f) => ['requires_review', 'insufficient_evidence'].includes(f.evaluation_status)).length;
          return (
            <Fragment key={x.id}>
              <TableRow hover sx={{ cursor: 'pointer' }} onClick={() => setOpen(open === x.id ? null : x.id)} aria-expanded={open === x.id}>
                <TableCell>{AGENT_ICON[x.status]}</TableCell><TableCell>{x.agent_name}</TableCell><TableCell><StatusChip status={x.status} /></TableCell>
                <TableCell align="right">{x.duration_ms != null ? `${x.duration_ms} ms` : '–'}</TableCell><TableCell align="right">{x.confidence != null ? `${Math.round(x.confidence * 100)}%` : '–'}</TableCell>
                <TableCell align="right">{x.input_tokens + x.output_tokens}</TableCell><TableCell>{x.llm_provider ?? '–'}</TableCell>
                <TableCell>{x.error_message ?? x.summary}{review > 0 && <Chip size="small" color="warning" sx={{ ml: 1 }} label={`${review} need human review`} />}</TableCell>
              </TableRow>
              {open === x.id && (
                <TableRow><TableCell colSpan={8} sx={{ bgcolor: 'action.hover' }}>
                  {fs.length ? fs.map((f) => (
                    <Box key={f.id} sx={{ mb: 1 }}>
                      <Stack direction="row" spacing={1} alignItems="center"><code>{f.finding_ref.split('-').slice(-2).join('-')}</code><SeverityChip severity={f.severity} /><StatusChip status={f.evaluation_status} /><Typography variant="body2" fontWeight={600}>{f.title}</Typography></Stack>
                      {f.evidence?.slice(0, 2).map((e, i) => <Typography key={i} variant="caption" color="text.secondary" component="div">{humanize(e.type)}: {formatItem(e.reference)} {e.excerpt ? `– ${formatItem(e.excerpt)}` : ''}</Typography>)}
                    </Box>
                  )) : <Typography variant="body2" color="text.secondary">This agent produced no findings (consolidation and supervision agents only coordinate).</Typography>}
                </TableCell></TableRow>
              )}
            </Fragment>
          );
        })}
        {execs.length > 0 && <TableRow><TableCell /><TableCell colSpan={4}><b>Total</b></TableCell><TableCell align="right"><b>{total}</b></TableCell><TableCell colSpan={2} /></TableRow>}
      </TableBody>
    </Table>
  );
}

function Clarifications({ ev, m }: { ev: Evaluation; m: NonNullable<Evaluation['canonical_model']> }) {
  const qc = useQueryClient();
  const { data: arch } = useArchitecture(ev.architecture_id);
  const answers = (arch as { clarification_answers?: Record<string, { answer: string; answered_at?: string }> } | undefined)?.clarification_answers ?? {};
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [error, setError] = useState<unknown>(null);
  const resolved = m.resolved_clarifications ?? [];
  const keyOf = (ref: string) => (m.components.find((c) => c.id === ref)?.name ?? ref).trim();
  const save = async (ref: string) => {
    try {
      await api.put(`/architectures/${ev.architecture_id}/clarifications`, { element: keyOf(ref), answer: draft[ref] ?? answers[keyOf(ref).toLowerCase()]?.answer ?? '' });
      setError(null);
      qc.invalidateQueries();
    } catch (e) { setError(e); }
  };
  return (
    <Section title={`Clarifications needed (${m.clarifications.length})`}>
      {m.clarifications.map((c, i) => {
        const saved = answers[keyOf(c.element_ref).toLowerCase()];
        return (
          <Alert key={i} severity={saved ? 'success' : 'warning'} sx={{ mb: 1 }}>
            <Typography variant="body2">{c.question}</Typography>
            {saved && <Typography variant="caption" display="block">Answered: {saved.answer}. {saved.answered_at && ev.started_at && Date.parse(saved.answered_at) < Date.parse(ev.started_at) ? 'This run used the answer; the question above says what is still missing.' : 'Re-run the evaluation to apply it.'}</Typography>}
            <Stack direction="row" spacing={1} sx={{ mt: 1 }}>
              <TextField size="small" label="Technology and role" value={draft[c.element_ref] ?? saved?.answer ?? ''} onChange={(e) => setDraft({ ...draft, [c.element_ref]: e.target.value })} sx={{ minWidth: 280 }} />
              <Button size="small" variant="outlined" onClick={() => save(c.element_ref)}>Save answer</Button>
            </Stack>
          </Alert>
        );
      })}
      {error != null && <Alert severity="error">{errorMessage(error)}</Alert>}
      {!m.clarifications.length && (
        <Typography variant="body2" color="text.secondary">{resolved.length ? 'No open questions.' : 'None. Every element was classified and connected.'}</Typography>
      )}
      {resolved.map((r, i) => (
        <Alert key={`resolved-${i}`} severity="info" sx={{ mt: 1 }}>
          <Typography variant="body2">This run used the saved answer for {keyOf(r.element_ref)}: {r.outcome}.</Typography>
          <Typography variant="caption" display="block">Answer: {r.answer}</Typography>
        </Alert>
      ))}
    </Section>
  );
}

function Model({ ev }: { ev: Evaluation }) {
  const m = ev.canonical_model;
  const { data } = useFindings(ev.id, { page: 1, page_size: 100 });
  if (!m) return <Alert severity="info">No model extracted.</Alert>;
  return (
    <Grid container spacing={2}>
      <Grid size={12}>
        <Section title={`Canonical model · ${m.components.length} components · ${m.connections.length} connections · extraction confidence ${Math.round(m.extraction_confidence * 100)}%`}>
          <ArchitectureGraph model={m} findings={data?.items ?? []} />
        </Section>
      </Grid>
      <Grid size={{ xs: 12, lg: 8 }}>
        <Section title="Components">
          <Table size="small" aria-label="Components">
            <TableHead><TableRow><TableCell>ID</TableCell><TableCell>Name</TableCell><TableCell>Type</TableCell><TableCell>Zone</TableCell><TableCell align="right">Confidence</TableCell><TableCell>Source</TableCell></TableRow></TableHead>
            <TableBody>
              {m.components.map((c) => (
                <TableRow key={c.id}><TableCell><code>{c.id}</code></TableCell><TableCell>{c.name}</TableCell><TableCell>{c.type}</TableCell><TableCell>{c.zone ?? '–'}</TableCell>
                  <TableCell align="right">{Math.round(c.confidence * 100)}%</TableCell><TableCell><Typography variant="caption">p{c.source.page} · {c.source.element_id ?? '–'} · {c.source.extraction_method}</Typography></TableCell></TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>
      </Grid>
      <Grid size={{ xs: 12, lg: 4 }}>
        <Stack spacing={2}>
          <Section title="Zones and trust boundaries">
            {[...m.deployment_zones, ...m.trust_boundaries].map((b) => <Typography key={b.id} variant="body2">{b.name} ({humanize(b.kind)}): {b.component_ids.length} components</Typography>)}
          </Section>
          <Clarifications ev={ev} m={m} />
          {ev.graph_stats && <Section title="Graph statistics"><Box component="pre" sx={{ m: 0, fontSize: 12 }}>{JSON.stringify(ev.graph_stats, null, 2)}</Box></Section>}
        </Stack>
      </Grid>
    </Grid>
  );
}

const DECISIONS = ['approved', 'approved_with_conditions', 'rejected', 'changes_requested', 'escalated', 'deferred'] as const;
const decisionSchema = z.object({ decision: z.enum(DECISIONS), comments: z.string().min(3, 'Add a short rationale'), conditions: z.string() })
  .refine((v) => v.decision !== 'approved_with_conditions' || v.conditions.trim().length > 0, { path: ['conditions'], message: 'List at least one condition' });

function Decision({ ev }: { ev: Evaluation }) {
  const can = useAuth((s) => s.can);
  const user = useAuth((s) => s.user);
  const qc = useQueryClient();
  const [error, setError] = useState<unknown>(null);
  const [confirm, setConfirm] = useState<z.infer<typeof decisionSchema> | null>(null);
  const [done, setDone] = useState<string | null>(null);
  const { control, handleSubmit, formState: { errors } } = useForm<z.infer<typeof decisionSchema>>({ resolver: zodResolver(decisionSchema), defaultValues: { decision: 'approved_with_conditions', comments: '', conditions: '' } });
  if (!can('approval:decide')) return <Alert severity="info">Only ARB reviewers can record a decision. Sign in as the ARB reviewer demo user.</Alert>;
  if (user?.email && [ev.created_by, ev.architecture_created_by].includes(user.email)) return <Alert severity="warning">You submitted this architecture or started this evaluation, so you cannot record its ARB decision (segregation of duties).</Alert>;
  if (done && !['deferred', 'escalated'].includes(done)) return <Alert severity="success">Decision recorded: {humanize(done)}. This evaluation is now final; re-evaluate the architecture to reconsider it.</Alert>;
  const final = ev.approvals?.find((a) => !['deferred', 'escalated'].includes(a.decision));
  if (final) return <Alert severity="info">This evaluation has a final ARB decision ({humanize(final.decision)}). Re-evaluate the architecture to reconsider it.</Alert>;
  if (ev.superseded_by) return <Alert severity="info">A newer evaluation exists. Record the ARB decision on the latest run.</Alert>;
  async function send(v: z.infer<typeof decisionSchema>) {
    try {
      await api.post(`/evaluations/${ev.id}/approvals`, { decision: v.decision, comments: v.comments, conditions: v.conditions.split('\n').map((c) => c.trim()).filter(Boolean) });
      setError(null);
      setDone(v.decision);
      qc.removeQueries({ queryKey: ['finding'] });
      qc.invalidateQueries();
    } catch (e) { setError(e); }
    setConfirm(null);
  }
  return (
    <Section title="Record ARB decision">
      {(ev.open_blocking_findings?.length ?? 0) > 0 && <Alert severity="error" sx={{ mb: 2 }}>Mandatory critical controls failed. Approval is refused until each blocking finding is resolved or has an approved waiver.</Alert>}
      <ErrorAlert error={error} />
      {done && <Alert severity="success" sx={{ mb: 2 }}>Decision recorded: {humanize(done)}</Alert>}
      <Stack component="form" spacing={2} onSubmit={handleSubmit((v) => setConfirm(v))} noValidate>
        <Controller name="decision" control={control} render={({ field }) => (
          <TextField {...field} select label="Decision">{DECISIONS.map((d) => <MenuItem key={d} value={d}>{humanize(d)}</MenuItem>)}</TextField>
        )} />
        <Controller name="comments" control={control} render={({ field }) => <TextField {...field} multiline minRows={3} label="Rationale" error={!!errors.comments} helperText={errors.comments?.message} />} />
        <Controller name="conditions" control={control} render={({ field }) => <TextField {...field} multiline minRows={2} label="Conditions (one per line)" error={!!errors.conditions} helperText={errors.conditions?.message} />} />
        <Box><Button type="submit" variant="contained">Submit decision</Button></Box>
      </Stack>
      <Dialog open={!!confirm} onClose={() => setConfirm(null)}>
        <DialogTitle>Confirm decision</DialogTitle>
        <DialogContent><Typography>Record "{confirm && humanize(confirm.decision)}" for {ev.architecture_name}? This is audited and notifies the solution architect.</Typography></DialogContent>
        <DialogActions><Button onClick={() => setConfirm(null)}>Cancel</Button><Button variant="contained" onClick={() => confirm && send(confirm)}>Confirm</Button></DialogActions>
      </Dialog>
    </Section>
  );
}
