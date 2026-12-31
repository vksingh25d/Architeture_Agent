import { AccountTree, Assessment, Gavel, Speed, Timer, Warning } from '@mui/icons-material';
import { Box, Chip, Grid, List, ListItemButton, ListItemText, MenuItem, Stack, Table, TableBody, TableCell, TableHead, TableRow, TextField, Typography } from '@mui/material';
import { Bar, BarChart, CartesianGrid, Cell, Legend, Line, LineChart, Pie, PieChart, PolarAngleAxis, PolarGrid, PolarRadiusAxis, Radar, RadarChart, ResponsiveContainer, Tooltip, XAxis, YAxis } from 'recharts';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useDashboard } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader, ScoreGauge, Section, StatCard, StatusChip, humanize } from '../components/common';
import { severityColor } from '../theme';

const PIE = ['#4f46e5', '#06b6d4', '#22c55e', '#f59e0b', '#ef4444', '#8b5cf6', '#64748b'];

export default function DashboardPage() {
  const [domain, setDomain] = useState('');
  const dq = domain ? `&business_domain=${encodeURIComponent(domain)}` : '';
  const { data, isLoading, error } = useDashboard(domain || undefined);
  const nav = useNavigate();
  if (isLoading) return <Loading />;
  if (error || !data) return <ErrorAlert error={error} />;
  const t = data.totals;
  const risk = Object.entries(data.risk_counts).map(([name, value]) => ({ key: name, name, value }));
  const status = Object.entries(data.architecture_status).map(([name, value]) => ({ key: name, name: humanize(name), value }));
  return (
    <Box>
      <PageHeader title="Architecture governance dashboard" subtitle="Compliance, risk and review throughput across the portfolio"
        actions={
          <Stack direction="row" spacing={1}>
          <TextField size="small" label="Search portfolio" placeholder="Name or reference, then Enter" sx={{ minWidth: 240 }}
            onKeyDown={(e) => { const v = (e.target as HTMLInputElement).value.trim(); if (e.key === 'Enter' && v) nav(`/architectures?search=${encodeURIComponent(v)}`); }} />
          <TextField select size="small" label="Business domain" value={domain} onChange={(e) => setDomain(e.target.value)} sx={{ minWidth: 200 }}>
            <MenuItem value="">All domains</MenuItem>
            {(data.business_domains ?? Object.keys(data.by_business_domain)).map((d) => <MenuItem key={d} value={d}>{d}</MenuItem>)}
          </TextField>
          </Stack>
        } />
      <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 1, mb: 2 }}>
        {['under_evaluation', 'approved', 'approved_with_conditions', 'rejected'].map((k) => (
          <Chip key={k} clickable label={`${humanize(k)}: ${t[k] ?? 0}`} onClick={() => nav(`/architectures?status=${k === 'under_evaluation' ? 'evaluating' : k}${domain ? `&business_domain=${encodeURIComponent(domain)}` : ''}`)} />
        ))}
      </Stack>
      <Grid container spacing={2.5}>
        <Grid size={{ xs: 12, sm: 6, lg: 2 }}><Box role="link" tabIndex={0} aria-label="Open Architectures" sx={{ cursor: 'pointer', height: '100%' }} onClick={() => nav('/architectures')} onKeyDown={(e) => e.key === 'Enter' && nav('/architectures')}><StatCard title="Architectures" value={t.architectures} icon={<AccountTree />} /></Box></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 2 }}><Box role="link" tabIndex={0} aria-label="Open Evaluations" sx={{ cursor: 'pointer', height: '100%' }} onClick={() => nav('/evaluations')} onKeyDown={(e) => e.key === 'Enter' && nav('/evaluations')}><StatCard title="Evaluations" value={t.evaluations} icon={<Assessment />} color="#06b6d4" hint={`${t.in_progress} in progress · ${t.failed} failed`} /></Box></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 2 }}><StatCard title="Avg. compliance" value={t.average_score ?? '–'} icon={<Speed />} color="#22c55e" /></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 2 }}><Box role="link" tabIndex={0} aria-label="Open Critical risks" sx={{ cursor: 'pointer', height: '100%' }} onClick={() => nav(`/evaluations?risk=critical${dq}`)} onKeyDown={(e) => e.key === 'Enter' && nav(`/evaluations?risk=critical${dq}`)}><StatCard title="Critical risks" value={data.risk_counts.critical ?? 0} icon={<Warning />} color={severityColor.critical} /></Box></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 2 }}><Box role="link" tabIndex={0} aria-label="Open Pending ARB" sx={{ cursor: 'pointer', height: '100%' }} onClick={() => nav('/reviews')} onKeyDown={(e) => e.key === 'Enter' && nav('/reviews')}><StatCard title="Pending ARB" value={t.pending_arb_reviews} icon={<Gavel />} color="#f59e0b" /></Box></Grid>
        <Grid size={{ xs: 12, sm: 6, lg: 2 }}><StatCard title="Avg. eval time" value={t.average_evaluation_seconds != null ? `${t.average_evaluation_seconds}s` : '–'} icon={<Timer />} color="#8b5cf6" /></Grid>

        <Grid size={{ xs: 12, lg: 8 }}>
          <Section title="Compliance trend">
            <ResponsiveContainer width="100%" height={260}>
              <LineChart data={data.compliance_trend} style={{ cursor: 'pointer' }} onClick={(s: unknown) => { const l = (s as { activeLabel?: string | number } | null)?.activeLabel; if (l != null) nav(`/evaluations?month=${String(l).slice(0, 7)}${dq}`); }}>
                <CartesianGrid strokeDasharray="3 3" /><XAxis dataKey="date" /><YAxis domain={[0, 100]} /><Tooltip /><Legend />
                <Line type="monotone" dataKey="average_score" name="Average score" stroke="#4f46e5" strokeWidth={3} dot={{ r: 5 }} />
                <Line type="monotone" dataKey="reviews" name="Reviews" stroke="#f59e0b" strokeWidth={2} dot={{ r: 4 }} />
              </LineChart>
            </ResponsiveContainer>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, lg: 4 }}>
          <Section title="Open risks by severity">
            <ResponsiveContainer width="100%" height={260}>
              <PieChart>
                <Pie data={risk} dataKey="value" nameKey="name" innerRadius={55} outerRadius={95} paddingAngle={3} label cursor="pointer" onClick={(d: unknown) => nav(`/evaluations?risk=${String((d as { name?: string }).name ?? '').toLowerCase()}${dq}`)}>
                  {risk.map((r) => <Cell key={r.name} fill={severityColor[r.name]} />)}
                </Pie>
                <Tooltip /><Legend />
              </PieChart>
            </ResponsiveContainer>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Section title="Domain compliance">
            <ResponsiveContainer width="100%" height={300}>
              <RadarChart data={data.domain_compliance} style={{ cursor: 'pointer' }} onClick={(s: unknown) => { const l = (s as { activeLabel?: string | number } | null)?.activeLabel; if (l != null) nav(`/evaluations?score_domain=${String(l)}${dq}`); }}>
                <PolarGrid /><PolarAngleAxis dataKey="domain" tickFormatter={humanize} /><PolarRadiusAxis domain={[0, 100]} />
                <Radar dataKey="average_score" name="Average score" stroke="#06b6d4" fill="#06b6d4" fillOpacity={0.45} /><Tooltip />
              </RadarChart>
            </ResponsiveContainer>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Section title="Architecture status">
            <ResponsiveContainer width="100%" height={300}>
              <BarChart data={status} layout="vertical" margin={{ left: 40 }}>
                <CartesianGrid strokeDasharray="3 3" /><XAxis type="number" allowDecimals={false} /><YAxis type="category" dataKey="name" width={140} /><Tooltip />
                <Bar dataKey="value" name="Architectures" cursor="pointer" onClick={(d: unknown) => nav(`/architectures?status=${String((d as { payload?: { key?: string } }).payload?.key ?? '')}${domain ? `&business_domain=${encodeURIComponent(domain)}` : ''}`)}>{status.map((s, i) => <Cell key={s.name} fill={PIE[i % PIE.length]} />)}</Bar>
              </BarChart>
            </ResponsiveContainer>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Section title="Most common compliance gaps">
            <List dense>
              {data.top_gaps.map((g) => (
                <Stack key={g.title} direction="row" justifyContent="space-between" role="link" tabIndex={0} onClick={() => nav(`/evaluations?gap=${encodeURIComponent(g.title)}${dq}`)} onKeyDown={(e) => e.key === 'Enter' && nav(`/evaluations?gap=${encodeURIComponent(g.title)}${dq}`)} sx={{ py: 0.75, borderBottom: 1, borderColor: 'divider', cursor: 'pointer', '&:hover': { bgcolor: 'action.hover' } }}>
                  <Typography variant="body2">{g.title}</Typography><Typography variant="body2" fontWeight={700}>{g.count}</Typography>
                </Stack>
              ))}
              {!data.top_gaps.length && <Typography color="text.secondary">No gaps yet. Run an evaluation.</Typography>}
            </List>
          </Section>
        </Grid>
        <Grid size={{ xs: 12, md: 6 }}>
          <Section title="Agent performance">
            <Table size="small" aria-label="Agent performance">
              <TableHead><TableRow><TableCell>Agent</TableCell><TableCell align="right">Runs</TableCell><TableCell align="right">Failed</TableCell><TableCell align="right">Avg ms</TableCell><TableCell align="right">Confidence</TableCell></TableRow></TableHead>
              <TableBody>
                {data.agent_statistics.map((a) => (
                  <TableRow key={a.agent}><TableCell>{a.agent}</TableCell><TableCell align="right">{a.runs}</TableCell><TableCell align="right">{a.failed}</TableCell><TableCell align="right">{a.avg_ms}</TableCell><TableCell align="right">{a.avg_confidence != null ? `${a.avg_confidence != null ? `${Math.round(a.avg_confidence * 100)}%` : '–'}` : '–'}</TableCell></TableRow>
                ))}
              </TableBody>
            </Table>
          </Section>
        </Grid>
        <Grid size={12}>
          <Section title="Recent evaluations">
            <List>
              {data.recent_evaluations.map((e) => (
                <ListItemButton key={e.id} onClick={() => nav(`/evaluations/${e.id}`)} sx={{ borderRadius: 2 }}>
                  <Box sx={{ mr: 2 }}><ScoreGauge score={e.overall_score} size={48} /></Box>
                  <ListItemText primary={e.architecture_name} secondary={`${e.reference} · ${new Date(e.created_date).toLocaleString()}`} />
                  <Stack direction="row" spacing={1}><StatusChip status={e.outcome} /><StatusChip status={e.status} /></Stack>
                </ListItemButton>
              ))}
            </List>
          </Section>
        </Grid>
      </Grid>
    </Box>
  );
}
