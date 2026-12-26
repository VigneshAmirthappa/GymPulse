import { Mix } from './mix.interface';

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
  target: number;
  forecast: number;
  gap: number; // 0 when on track
  on_track: boolean;
  mix: Mix; // the mix behind this plan
  actions: PlanAction[];
  brings: number; // all actions together
  still_short: number; // part of the gap the plan cannot close
}
