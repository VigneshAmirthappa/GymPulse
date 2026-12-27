// One member in the reply from backend/app/management/members.py
export interface Member {
  id: number;
  branch_id: number;
  branch_name: string;
  full_name: string;
  expiry_date: string; // such as "2026-12-30"
  churn_score: number | null; // chance of leaving, 0 to 1; null means not scored yet
  churn_risk: 'low' | 'medium' | 'high' | null; // null means not scored yet
}
