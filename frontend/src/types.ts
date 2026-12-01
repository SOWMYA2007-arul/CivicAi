export type Role = "citizen" | "officer" | "dept_head" | "admin";

export interface User {
  id: number;
  full_name: string;
  email: string;
  phone: string | null;
  role: Role;
  preferred_language: string;
  department: string | null;
  officer_level: number | null;
}

export interface ComplaintSummary {
  id: number;
  public_id: string;
  status: string;
  priority: "normal" | "high" | "emergency";
  category: string | null;
  category_name: string | null;
  department: string | null;
  created_at: string;
  updated_at: string;
  is_overdue: boolean;
  escalation_level: number;
  group_id: number | null;
  needs_human_review: boolean;
  formal_text: string;
  locality: string | null;
  lat: number | null;
  lng: number | null;
  assigned_to_me?: boolean;
}

export interface Media {
  id: number;
  kind: string;
  mime_type: string;
  url: string;
  analysis: Record<string, unknown>;
  created_at: string;
}

export interface Update {
  id: number;
  update_type: string;
  message: string;
  simplified_message: string | null;
  expected_completion_date: string | null;
  created_at: string;
  author: string;
}

export interface ComplaintDetail extends ComplaintSummary {
  original_text: string;
  original_language: string;
  normalized_text: string;
  formal_text_source: string;
  input_modes: string[];
  priority_reasons: string[];
  acknowledged_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  due_ack_at: string | null;
  due_resolve_at: string | null;
  expected_completion_date: string | null;
  location: {
    street: string | null;
    landmark: string | null;
    locality: string | null;
    manual_text: string | null;
    latitude: number | null;
    longitude: number | null;
    coord_source: string | null;
  } | null;
  media: Media[];
  assignment: { department: string; officer: string | null; designation: string | null; assigned_at: string } | null;
  updates: Update[];
  status_history: { from: string | null; to: string; note: string | null; at: string }[];
  escalations: { level: number; reason: string; at: string; to: string | null }[];
  group: { id: number; label: string; report_count: number } | null;
  ai_analysis?: {
    language: string;
    language_scores: Record<string, number>;
    category_pred: string | null;
    category_confidence: number | null;
    category_probs: Record<string, number>;
    category_method: string;
    entities: Record<string, { text: string } | null | unknown>;
    priority_pred: string | null;
    priority_details: { reasons?: string[]; method?: string; rule_hits?: { reason: string; level: string }[] };
    image_analysis: Record<string, unknown>;
    model_versions: Record<string, string>;
    review_status: string;
    transcript: string | null;
  } | null;
  citizen?: { name: string; email?: string; phone?: string };
  resolution_evidence?: { id: number; comparison: Record<string, number | string>; hint: string; change_score: number; created_at: string }[];
}

export interface ChatMessage {
  role: "citizen" | "assistant";
  content: string;
  meta: Record<string, unknown>;
  at: string;
}

export interface IntakeSession {
  session_id: number;
  status: string;
  assistant_message: string | null;
  quick_replies: string[];
  pending: string;
  ready_to_submit: boolean;
  understanding: {
    language: string | null;
    category: string | null;
    category_name: string | null;
    department: string | null;
    category_confidence: number;
    category_confirmed: boolean;
    entities: Record<string, { text: string; generic?: boolean } | null>;
    gps: { lat: number; lng: number; accuracy: number | null } | null;
    use_gps: boolean;
    manual_location: string | null;
    normalized_text: string | null;
    priority: string | null;
    priority_reasons: string[];
    photo_category: { category: string; confidence: number } | null;
    photos: number;
    voice_notes: number;
  };
  messages: ChatMessage[];
  submitted?: SubmitResult;
}

export interface SubmitResult {
  complaint_id: number;
  public_id: string;
  department: string | null;
  priority: string;
  formal_text: string;
  group_id: number | null;
}

export interface Notification {
  id: number;
  title: string;
  body: string;
  is_read: boolean;
  complaint_id: number | null;
  created_at: string;
}
