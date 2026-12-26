// What the backend sends. See backend/app/management/dashboard.py
export interface KeyNumbersReply {
  active_members: number;
  revenue_this_month: string; // money comes as text, such as "245500.00", so no paise are lost
  expiring_in_7_days: number;
  high_risk_members: number;
}
