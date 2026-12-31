import { Background, Controls, MarkerType, MiniMap, ReactFlow, type Edge, type Node } from '@xyflow/react';
import '@xyflow/react/dist/style.css';
import { Box, Chip, Stack, Typography, useTheme } from '@mui/material';
import { useMemo } from 'react';
import type { CanonicalModel } from '../api/types';

const LAYER_ORDER = ['presentation', 'edge', 'network', 'application', 'integration', 'data', 'security', 'identity', 'operations', 'ai', 'external', 'unknown'];
const LAYER_COLOR: Record<string, string> = {
  presentation: '#6366f1', edge: '#0ea5e9', network: '#0891b2', application: '#7c3aed', integration: '#db2777', data: '#059669',
  security: '#dc2626', identity: '#ea580c', operations: '#64748b', ai: '#9333ea', external: '#475569', unknown: '#94a3b8',
};

/** Interactive view of the extracted canonical model; nodes are grouped in columns by architecture layer. */
export default function ArchitectureGraph({ model, highlight = [], height = 460 }: { model: CanonicalModel; highlight?: string[]; height?: number }) {
  const theme = useTheme();
  const { nodes, edges } = useMemo(() => {
    const byLayer = new Map<string, number>();
    const nodes: Node[] = model.components.map((c) => {
      const layer = LAYER_ORDER.includes(c.layer) ? c.layer : 'unknown';
      const row = byLayer.get(layer) ?? 0;
      byLayer.set(layer, row + 1);
      const hot = highlight.includes(c.id);
      return {
        id: c.id,
        position: { x: LAYER_ORDER.indexOf(layer) * 210, y: row * 110 },
        data: {
          label: (
            <Box sx={{ textAlign: 'left' }}>
              <Typography variant="caption" sx={{ color: LAYER_COLOR[layer], fontWeight: 700, textTransform: 'uppercase' }}>{c.type.replace(/_/g, ' ')}</Typography>
              <Typography variant="body2" fontWeight={600} sx={{ lineHeight: 1.2 }}>{c.name}</Typography>
              <Typography variant="caption" color="text.secondary">{Math.round(c.confidence * 100)}% · {c.id}</Typography>
            </Box>
          ),
        },
        style: {
          width: 180, borderRadius: 10, padding: 8, background: theme.palette.background.paper, color: theme.palette.text.primary,
          border: `2px solid ${hot ? '#d32f2f' : LAYER_COLOR[layer]}`, boxShadow: hot ? '0 0 0 4px rgba(211,47,47,.25)' : undefined,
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
      style: { strokeDasharray: highlight.includes(e.source) || highlight.includes(e.target) ? '6 3' : undefined, stroke: e.encrypted === false ? '#d32f2f' : theme.palette.text.secondary, strokeWidth: e.encrypted === false ? 2.5 : 1.5 },
      labelStyle: { fontSize: 11, fontWeight: 600 },
    }));
    return { nodes, edges };
  }, [model, highlight, theme]);

  return (
    <Box>
      <Stack direction="row" spacing={1} sx={{ mb: 1, flexWrap: 'wrap', gap: 1 }}>
        {LAYER_ORDER.filter((l) => model.components.some((c) => c.layer === l)).map((l) => (
          <Chip key={l} size="small" label={l} sx={{ bgcolor: LAYER_COLOR[l], color: '#fff' }} />
        ))}
        <Chip size="small" variant="outlined" label="red animated edge = unencrypted" />
        {highlight.length > 0 && <Chip size="small" color="error" variant="outlined" label={`red border = ${new Set(highlight).size} component(s) with critical or blocking findings`} />}
      </Stack>
      <Box sx={{ height, border: 1, borderColor: 'divider', borderRadius: 2 }} aria-label="Architecture component graph">
        <ReactFlow nodes={nodes} edges={edges} fitView fitViewOptions={{ padding: 0.15 }} minZoom={0.05} colorMode={theme.palette.mode} proOptions={{ hideAttribution: true }}>
          <Background />
          <MiniMap pannable zoomable />
          <Controls />
        </ReactFlow>
      </Box>
    </Box>
  );
}
