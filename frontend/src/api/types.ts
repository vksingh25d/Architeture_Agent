export type Severity = "critical" | "high" | "medium" | "low" | "informational";
export type EvalStatus =
  | "compliant"
  | "partially_compliant"
  | "non_compliant"
  | "not_applicable"
  | "insufficient_evidence"
  | "requires_human_review";

export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}
export interface User {
  id: string;
  email: string;
  display_name: string;
  roles: string[];
  permissions?: string[];
  is_demo: boolean;
}

export interface ArchDocument {
  id: string;
  file_name: string;
  file_format: string;
  content_type: string;
  size_bytes: number;
  sha256: string;
  version: string;
  malware_scan_status: string;
  extraction_status: string;
  page_count: number | null;
  uploaded_by: string;
  uploaded_at: string;
}
export interface Architecture {
  id: string;
  reference: string;
  name: string;
  description: string | null;
  domain: string;
  application: string | null;
  business_owner: string | null;
  solution_architect: string | null;
  technology_stack: string[];
  architecture_type: string;
  environment: string;
  template_id: string | null;
  template_name: string | null;
  applicable_standards: string[];
  document_version: string;
  status: string;
  latest_score: number | null;
  is_demo: boolean;
  created_by: string;
  created_date: string;
  modified_date: string;
  documents: ArchDocument[];
  evaluations?: Evaluation[];
  history?: AuditEntry[];
}
export interface ScoringExplanation {
  manifest?: {
    standards?: {
      standard_id: string;
      name?: string | null;
      version?: string | null;
      status: string;
    }[];
  };
  lines?: string[];
  risk_counts?: Record<string, number>;
  blocking_findings?: string[];
  summary?: string;
  outcome_label?: string;
  [k: string]: unknown;
}
export interface Approval {
  architecture_name?: string | null;
  evaluation_reference?: string | null;
  id: string;
  decision: string;
  comments: string;
  conditions: string[];
  decided_by: string;
  decided_at?: string;
}
export interface Evaluation {
  locked_reason?: string | null;
  id: string;
  reference: string;
  architecture_id: string;
  architecture_name: string;
  architecture_type: string;
  status: string;
  stage: string;
  progress: number;
  attempt: number;
  started_at: string | null;
  completed_at: string | null;
  duration_seconds: number | null;
  overall_score: number | null;
  outcome: string | null;
  auto_approval_blocked: boolean;
  scoring_explanation: ScoringExplanation | null;
  supervisor_plan: Record<string, any> | null;
  error_message: string | null;
  total_input_tokens: number;
  total_output_tokens: number;
  estimated_cost_usd: number;
  is_demo: boolean;
  created_by: string;
  created_date: string;
  canonical_model?: CanonicalModel | null;
  scores?: DomainScore[];
  agent_executions?: AgentExecution[];
  approvals?: Approval[];
  open_blocking_findings?: string[];
  superseded_by?: string | null;
  superseded_by_id?: string | null;
  architecture_created_by?: string | null;
  graph_stats?: Record<string, any> | null;
}
export interface DomainScore {
  domain: string;
  weight: number;
  score: number;
  weighted_score: number;
  status: string;
  controls_evaluated: number;
  controls_passed: number;
  evidence_coverage: number;
  agent_confidence: number;
  explanation: string;
}
export interface AgentExecution {
  id: string;
  agent_code: string;
  agent_name: string;
  status: string;
  attempt: number;
  started_at: string | null;
  completed_at: string | null;
  duration_ms: number | null;
  confidence: number | null;
  summary: string | null;
  output: any;
  error_message: string | null;
  input_tokens: number;
  output_tokens: number;
  llm_provider: string | null;
}
export interface Recommendation {
  text: string;
  priority: string;
  effort: string;
}
export interface Evidence {
  type: string;
  reference: string;
  excerpt: string | null;
  location: string | null;
  score: number | null;
}
export interface Finding {
  id: string;
  finding_ref: string;
  evaluation_id: string;
  standard_id: string | null;
  rule_id: string | null;
  agent_code: string;
  agent_name: string;
  domain: string;
  title: string;
  description: string;
  severity: Severity;
  evaluation_status: EvalStatus;
  evaluation_method: string;
  is_mandatory: boolean;
  diagram_reference: string | null;
  component_keys: string[];
  confidence: number;
  assigned_owner: string | null;
  remediation_status: string;
  architect_comment: string | null;
  review_decision: string | null;
  created_by: string;
  modified_by: string;
  modified_date: string;
  recommendations?: Recommendation[];
  evidence?: Evidence[];
  waivers?: Waiver[];
}
export interface Approval {
  id: string;
  evaluation_id: string;
  architecture_id: string;
  decision: string;
  comments: string;
  conditions: string[];
  decided_by: string;
  decided_by_role: string;
  created_date: string;
}
export interface Waiver {
  locked_reason?: string | null;
  finding_ref?: string | null;
  finding_title?: string | null;
  architecture_name?: string | null;
  evaluation_reference?: string | null;
  finding_severity?: string | null;
  decision_comment?: string | null;
  id: string;
  finding_id: string;
  evaluation_id: string;
  reason: string;
  owner: string;
  expiry_date: string;
  status: string;
  approved_by: string | null;
  compensating_controls: string | null;
  requested_by: string;
  created_date: string;
}
export interface TemplateVersion {
  id: string;
  version: string;
  effective_from: string;
  effective_to: string | null;
  mandatory_sections: string[];
  mandatory_views: unknown[];
  required_metadata: string[];
  required_components: unknown[];
  expected_relationships: unknown[];
  applicable_standards: string[];
  state?: "current" | "effective" | "scheduled" | "expired";
  validation_rules: string[];
  scoring_weights: Record<string, number> | null;
}
export interface Template {
  id: string;
  code: string;
  name: string;
  architecture_type: string;
  description: string | null;
  current_version: string | null;
  current_version_id?: string | null;
  is_active: boolean;
  versions: TemplateVersion[];
}
export interface StandardVersion {
  id: string;
  version: string;
  effective_date: string;
  approval_status: string;
  chunk_count: number;
  source_file_name: string | null;
  state?: string;
  created_by?: string | null;
}
export interface Standard {
  id: string;
  standard_id: string;
  name: string;
  description: string | null;
  domain: string;
  classification: string;
  severity: string;
  applicability_conditions: string | null;
  validation_logic: string | null;
  effective_date: string;
  version: string;
  owner: string | null;
  approval_status: string;
  reference_document: string | null;
  is_demo: boolean;
  versions: StandardVersion[];
  content?: string;
  current_content?: string;
  current_content_length?: number;
  current_content_truncated?: boolean;
}
export interface AuditEntry {
  id: string;
  timestamp: string;
  actor: string;
  action: string;
  entity_type: string;
  entity_id: string | null;
  correlation_id: string | null;
  details: Record<string, any> | null;
}
export interface Agent {
  id: string;
  code: string;
  name: string;
  domain: string;
  description: string;
  weight: number;
  is_enabled: boolean;
  version: string;
  responsibilities: string[];
}
export interface Rule {
  id: string;
  rule_id: string;
  version: string;
  name: string;
  description: string;
  domain: string;
  severity: Severity;
  standard_id: string | null;
  is_mandatory: boolean;
  is_enabled: boolean;
  rule_type: string;
}

export interface SourceRef {
  document_id: string | null;
  page: number;
  element_id: string | null;
  bbox: number[] | null;
  extraction_method: string;
}
export interface CanonicalComponent {
  id: string;
  name: string;
  type: string;
  technology: string | null;
  layer: string;
  zone: string | null;
  confidence: number;
  source: SourceRef;
  properties: Record<string, string | number | boolean | null>;
  needs_clarification: boolean;
}
export interface CanonicalConnection {
  id: string | null;
  source: string;
  target: string;
  protocol: string | null;
  label: string | null;
  direction: string;
  encrypted: boolean | null;
  authentication: string | null;
  data_classification: string | null;
  confidence: number;
  source_ref: SourceRef | null;
}
export interface Boundary {
  id: string;
  name: string;
  kind: string;
  component_ids: string[];
  confidence: number;
}
export interface CanonicalModel {
  architecture_id: string;
  title: string | null;
  components: CanonicalComponent[];
  connections: CanonicalConnection[];
  trust_boundaries: Boundary[];
  deployment_zones: Boundary[];
  external_systems: { id: string; name: string; description: string | null }[];
  text_annotations: string[];
  unknown_elements: string[];
  clarifications: { element_ref: string; question: string; reason: string }[];
  resolved_clarifications?: {
    element_ref: string;
    answer: string;
    outcome: string;
  }[];
  extraction_confidence: number;
  extraction_methods: string[];
}
export interface Dashboard {
  totals: Record<string, number | null>;
  architecture_status: Record<string, number>;
  evaluation_status: Record<string, number>;
  approval_status: Record<string, number>;
  risk_counts: Record<string, number>;
  domain_compliance: { domain: string; average_score: number }[];
  compliance_trend: { date: string; average_score: number; count: number }[];
  by_business_domain: Record<string, number>;
  agent_statistics: {
    agent: string;
    runs: number;
    failed: number;
    avg_ms: number;
    avg_confidence: number | null;
  }[];
  business_domains?: string[];
  top_gaps: { title: string; count: number }[];
  recent_evaluations: Evaluation[];
}
export interface Adapters {
  environment: string;
  auth_mode: string;
  adapters: Record<string, string>;
}
