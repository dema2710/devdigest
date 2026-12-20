export type RunStatus = 'queued' | 'running' | 'awaiting_approval' | 'approved' | 'failed';
export type ApprovalStatus = 'pending' | 'changes_requested' | 'approved';
export type AgentStatus =
  | 'waiting'
  | 'running'
  | 'completed'
  | 'failed'
  | 'needs_revision'
  | 'awaiting_approval';

export interface AgentInfo {
  name: string;
  label: string;
  description: string;
  status: AgentStatus;
  attempts: number;
  duration_ms: number | null;
  summary: string;
  error: string | null;
  started_at: string | null;
  completed_at: string | null;
  details: Record<string, unknown>;
}

export interface PendingApprovalInfo {
  title: string;
  word_count: number;
  fact_check_status: string | null;
  fact_check_approved: boolean | null;
  unresolved_issues: string[];
  cycle: number;
  human_revision_count: number;
  max_human_revisions: number;
}

export interface RunSummary {
  run_id: string;
  topic: string;
  target_audience: string;
  target_word_count: number;
  writing_style: string;
  status: RunStatus;
  current_stage: string;
  approval_status: ApprovalStatus;
  created_at: string;
  updated_at: string;
  progress_percent: number;
  source_count: number;
  word_count: number;
  article_title: string | null;
  fact_check_status: string | null;
  fact_check_approved: boolean | null;
  seo_title: string | null;
  seo_slug: string | null;
  error_message: string | null;
  execution_mode: string;
  is_demo: boolean;
  revision_count: number;
  human_revision_count: number;
  max_revisions: number;
  agents_completed: number;
  agents_total: number;
  is_awaiting_approval: boolean;
}

export interface RunDetail extends RunSummary {
  agents: AgentInfo[];
  pending_approval: PendingApprovalInfo | null;
  approved_at: string | null;
  max_human_revisions: number;
}

export interface RunListResponse {
  runs: RunSummary[];
  total: number;
}

export interface StatusResponse {
  run_id: string;
  status: RunStatus;
  current_stage: string;
  approval_status: ApprovalStatus;
  revision_count: number;
  human_revision_count: number;
  max_revisions: number;
  max_human_revisions: number;
  progress_percent: number;
  agents: AgentInfo[];
  pending_approval: PendingApprovalInfo | null;
  error_message: string | null;
  fact_check_status: string | null;
  fact_check_approved: boolean | null;
  updated_at: string;
  is_awaiting_approval: boolean;
}

export interface HealthResponse {
  status: string;
  app: string;
  version: string;
  llm_configured: boolean;
  llm_model: string;
  llm_base_url: string;
  tracing_mode: string;
  langsmith_enabled: boolean;
  max_revisions: number;
  database: string;
}

export interface PipelineEvent {
  id: number;
  run_id: string;
  type: string;
  agent: string | null;
  message: string;
  data: Record<string, unknown>;
  created_at: string;
}

export interface SourceFinding {
  id: string;
  source_ref: number;
  statement: string;
  finding_type: 'fact' | 'opinion' | 'benchmark' | 'argument' | 'limitation' | string;
  evidence_quote: string;
  confidence: 'high' | 'medium' | 'low' | string;
  topics: string[];
}

export interface SourceOut {
  ref: number;
  title: string;
  url: string;
  domain: string;
  publication_date: string | null;
  description: string;
  source_type: string;
  credibility_score: number;
  credibility_level: string;
  relevance_score: number;
  retrieved_at: string | null;
  findings: SourceFinding[];
}

export interface ResearchQuestion {
  id: string;
  question: string;
  rationale?: string;
}

export interface RefStatement {
  statement: string;
  source_refs: number[];
}

export interface Contradiction {
  description: string;
  source_refs: number[];
  positions: string[];
}

export interface SourcesResponse {
  run_id: string;
  topic: string;
  total: number;
  sources: SourceOut[];
  research_questions: ResearchQuestion[];
  key_facts: RefStatement[];
  supporting_evidence: RefStatement[];
  contradictory_findings: Contradiction[];
  limitations: string[];
  research_diagnostics: string[];
  search_queries: string[];
}

export type ClaimStatus = 'VERIFIED' | 'PARTIALLY_SUPPORTED' | 'UNSUPPORTED' | 'CONTRADICTED';

export interface FactCheckClaim {
  id: string;
  claim: string;
  section: string;
  cited_source_refs: number[];
  supporting_source_refs: number[];
  status: ClaimStatus;
  explanation: string;
  issue_type: string;
  suggested_fix: string;
}

export interface CitationIssue {
  claim_id: string | null;
  claim: string;
  issue_type: string;
  cited_source_refs: number[];
  details: string;
  suggested_fix: string;
}

export interface FactCheckReport {
  draft_version: number;
  checked_at: string;
  total_claims: number;
  verified: number;
  partially_supported: number;
  unsupported: number;
  contradicted: number;
  claims: FactCheckClaim[];
  citation_issues: CitationIssue[];
  revision_instructions: string[];
  overall_status: 'verified' | 'verified_with_caveats' | 'requires_revision' | string;
  approved: boolean;
  summary: string;
  citation_map: Record<string, number>;
  invalid_citations: number[];
}

export interface RevisionHistoryItem {
  version: number;
  title: string;
  word_count: number;
  origin: string;
  revision_reason: string;
  feedback: string;
  created_at: string;
}

export interface ApprovalHistoryItem {
  decision: 'approved' | 'changes_requested' | string;
  feedback: string;
  created_at: string;
}

export interface FactCheckResponse {
  run_id: string;
  latest: FactCheckReport | null;
  history: FactCheckReport[];
  revision_history: RevisionHistoryItem[];
  approvals: ApprovalHistoryItem[];
  total_revisions: number;
  max_revisions: number;
  human_revision_count: number;
  max_human_revisions: number;
}

export interface SEOData {
  seo_title: string;
  meta_description: string;
  primary_keyword: string;
  secondary_keywords: string[];
  slug: string;
  tags: string[];
  excerpt: string;
  generated_at?: string;
  run_id?: string;
}

export interface FactCheckSummary {
  draft_version: number | null;
  overall_status: string | null;
  approved: boolean | null;
  total_claims: number;
  verified: number;
  partially_supported: number;
  unsupported: number;
  contradicted: number;
  citation_issues: number;
  checked_draft_matches_article: boolean;
}

export interface ReferenceOut {
  ref: number;
  title: string;
  url: string;
  domain: string;
  source_type: string;
}

export interface ArticleResponse {
  run_id: string;
  title: string;
  markdown: string;
  word_count: number;
  draft_version: number;
  is_human_edited: boolean;
  updated_at: string | null;
  approval_status: ApprovalStatus;
  run_status: RunStatus;
  can_edit: boolean;
  seo: SEOData | null;
  fact_check_summary: FactCheckSummary | null;
  references: ReferenceOut[];
  citations_used: number[];
  source_count: number;
  target_word_count: number;
}

export interface ResearchCreatePayload {
  topic: string;
  target_audience: string;
  target_word_count: number;
  writing_style: string;
}

export interface ResearchCreateResponse {
  run_id: string;
  status: string;
  topic: string;
  created_at: string;
  execution_mode: string;
}

export interface ApprovalResponse {
  run_id: string;
  status: string;
  approval_status: string;
  message: string;
  approved_at: string | null;
}

export interface ChangeRequestResponse {
  run_id: string;
  status: string;
  approval_status: string;
  message: string;
  human_revision_count: number;
}
