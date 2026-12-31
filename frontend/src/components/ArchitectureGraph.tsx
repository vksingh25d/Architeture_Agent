import { Background, Controls, MarkerType, MiniMap, ReactFlow, type Edge, type Node } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Box, Chip, List, ListItem, ListItemText, Stack, Typography, useTheme } from '@mui/material';
import { useMemo, useState } from 'react';
import type { CanonicalModel } from '../api/types';

const LAYER_ORDER = ['presentation', 'edge', 'network', 'application', 'integration', 'data', 'security', 'identity', 'operations', 'ai', 'external', 'unknown'];
const LAYER_COLOR: Record<string, string> = {
  presentation: '#6366f1', edge: '#0ea5e9', network: '#0891b2', application: '#7c3aed', integration: '#db2777', data: '#059669',
  security: '#dc2626', identity: '#ea580c', operations: '#64748b', ai: '#9333ea', external: '#475569', unknown: '#94a3b8',
};

export type GraphFinding = { id: string; title: string; severity: string; evaluation_status: string; evaluation_method: string; component_keys: string[]; remediation_status?: string; rule_id?: string | null };
type Risk = 'critical' | 'flow' | 'gap';
const RISK_BORDER: Record<Risk, string> = { critical: '3px solid #d32f2f', flow: '2px dashed #ed6c02', gap: '2px solid #f9a825' };
const RISK_LABEL: Record<Risk, string> = { critical: 'critical gap', flow: 'missing or unsafe connection', gap: 'other open gap' };
const OPEN = ['non_compliant', 'partially_compliant'];

function riskOf(id: string, findings: GraphFinding[], highlight: string[]): Risk | null {
  const open = findings.filter((f) => f.component_keys.includes(id) && OPEN.includes(f.evaluation_status) && !['waived', 'resolved'].includes(f.remediation_status ?? ''));
  if (open.some((f) => f.severity === 'critical') || highlight.includes(id)) return 'critical';
  if (open.some((f) => f.evaluation_method === 'graph' && !/GRAPH-003|single point/i.test(`${f.rule_id ?? ''} ${f.title}`))) return 'flow';
  return open.length ? 'gap' : null;
}

/** Interactive view of the extracted canonical model; nodes are grouped in columns by architecture layer. Click a node for its findings. */
export default function ArchitectureGraph({ model, findings = [], highlight = [], height = 460 }: { model: CanonicalModel; findings?: GraphFinding[]; highlight?: string[]; height?: number }) {
  const theme = useTheme();
  const [picked, setPicked] = useState<string | null>(null);
  const { nodes, edges } = useMemo(() => {
    const byLayer = new Map<string, number>();
    const nodes: Node[] = model.components.map((c) => {
      const layer = LAYER_ORDER.includes(c.layer) ? c.layer : 'unknown';
      const row = byLayer.get(layer) ?? 0;
      byLayer.set(layer, row + 1);
      const risk = riskOf(c.id, findings, highlight);
      return {
        id: c.id,
        position: { x: LAYER_ORDER.indexOf(layer) * 210, y: row * 110 },
        data: {
          label: (
            <Box sx={{ textAlign: 'left' }}>
              <Typography variant="caption" sx={{ color: LAYER_COLOR[layer], fontWeight: 700, textTransform: 'uppercase' }}>{c.type.replace(/_/g, ' ')}</Typography>
              <Typography variant="body2" fontWeight={600} sx={{ lineHeight: 1.2 }}>{c.name}</Typography>
              <Typography variant="caption" color="text.secondary">{Math.round(c.confidence * 100)}% · {c.id}{findings.some((f) => f.component_keys.includes(c.id) && f.remediation_status === 'waived') ? ' · has waived findings' : ''}</Typography>
            </Box>
          ),
        },
        style: {
          width: 180, borderRadius: 10, padding: 8, background: theme.palette.background.paper, color: theme.palette.text.primary,
          border: risk ? RISK_BORDER[risk] : `2px solid ${LAYER_COLOR[layer]}`, boxShadow: risk === 'critical' ? '0 0 0 4px rgba(211,47,47,.25)' : undefined, cursor: 'pointer',
        },
      };
    });
    const edges: Edge[] = model.connections.map((e, i) => ({
      id: e.id ?? `e${i}`,
      source: e.source,
      target: e.target,
      label: e.protocol ?? e.label ?? undefined,
      animated: e.encrypted === false,
      markerEnd: { type: MarkerType.ArrowClosed },
      style: { strokeDasharray: riskOf(e.source, findings, highlight) === 'flow' || riskOf(e.target, findings, highlight) === 'flow' ? '6 3' : undefined, stroke: e.encrypted === false ? '#d32f2f' : theme.palette.text.secondary, strokeWidth: e.encrypted === false ? 2.5 : 1.5 },
      labelStyle: { fontSize: 11, fontWeight: 600 },
    }));
    return { nodes, edges };
  }, [model, findings, highlight, theme]);
  const counts = (['critical', 'flow', 'gap'] as Risk[]).map((r) => [r, model.components.filter((c) => riskOf(c.id, findings, highlight) === r).length] as const);
  const node = model.components.find((c) => c.id === picked);
  const nodeFindings = findings.filter((f) => picked && f.component_keys.includes(picked));

  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ mb: 1, flexWrap: 'wrap', gap: 1 }}>
        {LAYER_ORDER.filter((l) => model.components.some((c) => c.layer === l)).map((l) => (
          <Chip key={l} size="small" label={l} sx={{ bgcolor: LAYER_COLOR[l], color: '#fff' }} />
        ))}
        <Chip size="small" variant="outlined" label="red animated edge = unencrypted" />
        {counts.filter(([, n]) => n > 0).map(([r, n]) => <Chip key={r} size="small" variant="outlined" sx={{ border: RISK_BORDER[r] }} label={`${n} × ${RISK_LABEL[r]}`} />)}
      </Stack>
      <Box sx={{ height, border: 1, borderColor: 'divider', borderRadius: 2 }} aria-label="Architecture component graph">
        <ReactFlow nodes={nodes} edges={edges} onNodeClick={(_, n) => setPicked(n.id)} onPaneClick={() => setPicked(null)} fitView fitViewOptions={{ padding: 0.15 }} minZoom={0.05} colorMode={theme.palette.mode} proOptions={{ hideAttribution: true }}>
          <Background />
          <MiniMap pannable zoomable />
          <Controls />
        </ReactFlow>
      </Box>
      {node && (
        <Box sx={{ mt: 1.5, p: 1.5, border: 1, borderColor: 'divider', borderRadius: 2 }} aria-live="polite">
          <Typography variant="subtitle2">{node.name} ({node.id}) · {node.type.replace(/_/g, ' ')}</Typography>
          {nodeFindings.length ? (
            <List dense>{nodeFindings.map((f) => <ListItem key={f.id} disableGutters><ListItemText primary={f.title} secondary={`${f.severity} · ${f.evaluation_status.replace(/_/g, ' ')} · ${f.evaluation_method}`} /></ListItem>)}</List>
          ) : <Typography variant="body2" color="text.secondary">No findings reference this component.</Typography>}
        </Box>
      )}
    </Box>
  );
}
