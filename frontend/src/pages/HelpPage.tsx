import { Box, Card, CardContent, Step, StepContent, StepLabel, Stepper, Typography } from '@mui/material';
import { PageHeader } from '../components/common';

const STEPS = [
  ['Submit an architecture', 'Go to Submit architecture. Enter metadata (domain, type, owner, template), then upload diagrams: PNG, JPG, PDF, SVG, draw.io or VSDX up to 25 MB. Each file is checked for type, size and malware before storage.'],
  ['Run the evaluation', 'On the architecture page, choose Evaluate. Extraction builds a canonical JSON model (components, connections, zones, trust boundaries) with a confidence score and source location for each element.'],
  ['Watch the agents', 'The supervisor picks the specialist agents. Graph validation runs, then each agent runs its deterministic rules and RAG-grounded checks. Progress updates live.'],
  ['Read the results', 'You get a weighted overall score, domain scores, findings with severity, evidence and citations, and recommendations. If a mandatory critical control fails, automatic approval is blocked.'],
  ['Review findings', 'Architects accept, reject or modify each finding with a comment. Request a time-bound waiver, with an owner and compensating controls, for any accepted risk.'],
  ['ARB decision', 'An ARB reviewer (never the submitter, never an agent) approves, approves with conditions, rejects, requests changes, escalates or defers. Every action is in the audit trail.'],
  ['Reports', 'Download PDF, Excel, HTML or JSON reports, or compare two evaluations to track remediation.'],
];

export default function HelpPage() {
  return (
    <Box>
      <PageHeader title="User guide" subtitle="From diagram to ARB decision in seven steps" />
      <Card><CardContent>
        <Stepper orientation="vertical" activeStep={-1} nonLinear>
          {STEPS.map(([t, d]) => (
            <Step key={t} expanded><StepLabel><Typography fontWeight={700}>{t}</Typography></StepLabel><StepContent><Typography variant="body2">{d}</Typography></StepContent></Step>
          ))}
        </Stepper>
      </CardContent></Card>
    </Box>
  );
}
