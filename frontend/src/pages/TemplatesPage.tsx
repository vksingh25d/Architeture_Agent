import { ExpandMore } from '@mui/icons-material';
import { Accordion, AccordionDetails, AccordionSummary, Box, Chip, Grid, Stack, Typography } from '@mui/material';
import { useTemplates } from '../api/hooks';
import { ErrorAlert, Loading, PageHeader } from '../components/common';

const List = ({ title, items }: { title: string; items: string[] }) => (
  <Box sx={{ mb: 1.5 }}>
    <Typography variant="subtitle2" color="text.secondary">{title}</Typography>
    <Stack direction="row" sx={{ flexWrap: 'wrap', gap: 0.75, mt: 0.5 }}>{items.length ? items.map((i) => <Chip key={i} size="small" label={i} />) : <Typography variant="body2">–</Typography>}</Stack>
  </Box>
);

export default function TemplatesPage() {
  const { data, isLoading, error } = useTemplates();
  return (
    <Box>
      <PageHeader title="Architecture templates" subtitle="Versioned templates that define mandatory sections, views, components and scoring weights" />
      {isLoading && <Loading />}
      <ErrorAlert error={error} />
      {data?.map((t) => {
        const v = t.versions.find((x) => x.version === t.current_version) ?? t.versions[0];
        return (
          <Accordion key={t.id} disableGutters>
            <AccordionSummary expandIcon={<ExpandMore />}>
              <Stack direction="row" spacing={2} alignItems="center" sx={{ width: '100%' }}>
                <Typography fontWeight={700}>{t.name}</Typography>
                <Chip size="small" label={t.code} /><Chip size="small" color="primary" label={`v${t.current_version}`} />
                <Typography variant="body2" color="text.secondary" sx={{ display: { xs: 'none', md: 'block' } }}>{t.description}</Typography>
              </Stack>
            </AccordionSummary>
            <AccordionDetails>
              {v && (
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
                    <List title="Scoring weights" items={Object.entries(v.scoring_weights ?? {}).map(([k, w]) => `${k} ${Math.round(w * 100)}%`)} />
                    <Typography variant="caption" color="text.secondary">Effective {v.effective_from}{v.effective_to ? ` to ${v.effective_to}` : ''} · {t.versions.length} version(s)</Typography>
                  </Grid>
                </Grid>
              )}
            </AccordionDetails>
          </Accordion>
        );
      })}
    </Box>
  );
}
