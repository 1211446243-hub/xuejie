export interface MetaInfo {
  name: string;
  author: string;
  author_name: string;
}

export interface Me {
  email: string;
  has_key: boolean;
  key_hint: string;
  provider: string;
  base_url: string;
  model: string;
  quota_remaining: number;
  platform_configured: boolean;
  role?: "" | "author" | "examinee";
}

export interface ProviderPreset {
  id: string;
  label: string;
  base_url: string;
  model: string;
}

export interface SettingsInfo extends Me {
  providers: ProviderPreset[];
}

export interface Plan {
  id: string;
  name: string;
  credits: number;
  summary: string;
  description: string;
}

export interface StoreOrder {
  id: number;
  plan_id: string;
  plan_name: string;
  credits: number;
  created_at: string;
}

export interface StoreInfo {
  platform_configured: boolean;
  platform_message: string;
  remaining: number;
  plans: Plan[];
  orders: StoreOrder[];
}

export interface Option {
  key: string;
  text: string;
}

export interface PublicQuestion {
  id: number;
  type: "single_choice" | "fill_blank" | "short_answer";
  difficulty: string;
  stem: string;
  options: Option[];
}

export interface PracticeSheet {
  id: number;
  status: string;
  stage: string;
  grade: string;
  subject: string;
  topic: string;
  difficulty: string;
  count: number;
  questions: PublicQuestion[];
  undo_ids?: number[];
}

export interface RecordSummary {
  id: number;
  created_at: string;
  submitted_at: string | null;
  stage: string;
  grade: string;
  subject: string;
  topic: string;
  difficulty: string;
  count: number;
  status: string;
  score: number | null;
  total: number | null;
  ratio: number | null;
  kind?: string;
  variant?: string;
  exam_type?: string;
  practice_status?: string;
}

export interface ReviewItem {
  id: number;
  type: PublicQuestion["type"];
  difficulty: string;
  knowledge_point: string;
  stem: string;
  options: Option[];
  user_answer: string;
  answer: string;
  accepted_answers: string[];
  explanation: string;
  rubric: string;
  correct: boolean;
  score: number;
  max_score: number;
  comment: string;
  judgement: string;
}

export interface ReviewResult {
  score: number;
  total: number;
  ratio: number;
  detail_note: string;
  knowledge_points: string[];
  assumptions: string[];
  items: ReviewItem[];
}

export interface RecordDetail extends RecordSummary {
  result: ReviewResult;
}

export const STAGES = ["小学", "初中", "高中", "大学", "研究生", "自定义"] as const;
export const DIFFICULTIES = ["易", "中", "难", "混合"] as const;
export const QUESTION_TYPES = ["单选题", "填空题", "简答题"] as const;

export const TYPE_LABEL: Record<string, string> = {
  single_choice: "单选题",
  multiple_choice: "多选题",
  fill_blank: "填空题",
  short_answer: "简答题",
  problem_solving: "解答题",
  cloze_choice: "完形填空",
  banked_cloze: "选句填空",
  writing: "写作题",
  true_false: "判断题",
};
