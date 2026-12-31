import { alpha, createTheme } from '@mui/material/styles';

export const brand = { primary: '#4f46e5', secondary: '#06b6d4', gradient: 'linear-gradient(135deg, #4f46e5 0%, #7c3aed 45%, #06b6d4 100%)' };

export const severityColor: Record<string, string> = { critical: '#d32f2f', high: '#f57c00', medium: '#fbc02d', low: '#0288d1', informational: '#78909c' };
export const statusColor: Record<string, string> = {
  compliant: '#2e7d32', minor_gaps: '#7cb342', partially_compliant: '#f9a825', significant_gaps: '#f57c00', non_compliant: '#d32f2f',
  not_applicable: '#90a4ae', insufficient_evidence: '#8e24aa', requires_human_review: '#5e35b1',
};

export function makeTheme(mode: 'light' | 'dark') {
  return createTheme({
    palette: {
      mode,
      primary: { main: brand.primary },
      secondary: { main: brand.secondary },
      background: mode === 'light' ? { default: '#f5f7fb', paper: '#ffffff' } : { default: '#0b1020', paper: '#121a2e' },
    },
    shape: { borderRadius: 12 },
    typography: { fontFamily: '"Inter", "Segoe UI", Roboto, Arial, sans-serif', h4: { fontWeight: 700 }, h5: { fontWeight: 700 }, h6: { fontWeight: 600 } },
    components: {
      MuiCard: { styleOverrides: { root: { boxShadow: '0 1px 3px rgba(16,24,40,.06), 0 1px 2px rgba(16,24,40,.04)', border: `1px solid ${alpha('#94a3b8', 0.18)}` } } },
      MuiButton: { styleOverrides: { root: { textTransform: 'none', fontWeight: 600 } } },
      MuiChip: { styleOverrides: { root: { fontWeight: 600 } } },
    },
  });
}
