// Reply from backend/app/management/dashboard.py
export interface KeyNumbersReply {
  active_members: number;
  revenue_this_month: string; // text such as "245500.00", so no paise are lost
  expiring_in_7_days: number;
  high_risk_members: number;
}

// Reply from backend/app/ml/forecast.py

// Likely, lowest and highest amount for one month, in rupees
export interface ForecastMonth {
  month: string; // such as "2027-01"
  guess: number;
  low: number;
  high: number;
}

export interface RevenueForecastReply {
  branch_name: string; // "All branches" for the whole gym
  range_chance: number; // 0.8 means right 8 times in 10
  months: ForecastMonth[]; // up to the end of next quarter
  next_quarter: { start: string; guess: number; low: number; high: number };
}

// Reply from backend/app/ml/planner.py

// One way to earn more, such as signing up new members
export interface PlanAction {
  lever: 'renewals' | 'new_members' | 'pt' | 'upgrades';
  count: number; // how many to do
  value: number; // what one brings, in rupees
  limit: number | null; // null means no limit
  brings: number; // count x value
}

export interface TargetPlanReply {
  branch_name: string;
  quarter_start: string; // such as "2027-01-01"
  target: number | null; // null means no goal set yet
  forecast: number;
  gap: number | null; // 0 when on track, null without a goal
  on_track: boolean | null; // null without a goal
  mix: Mix; // the mix behind this plan
  actions: PlanAction[];
  brings: number; // all actions together
  still_short: number | null; // part of the gap the plan cannot close
}

// Share of the gap for each action, in %, such as { renewals: 40, ... }
export type Mix = Record<PlanAction['lever'], number>;

// Same, while typing; null means an empty box
export type MixDraft = Record<PlanAction['lever'], number | null>;

// Sent to backend/app/ml/planner.py to save a goal
export interface NewGoal {
  branch_id: number;
  target_amount: number | null; // null while the box is empty
}
