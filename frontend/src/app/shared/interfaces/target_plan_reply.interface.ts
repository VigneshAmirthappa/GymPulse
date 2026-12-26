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
  target: number | null; // null means no goal set yet
  forecast: number;
  gap: number | null; // 0 when on track, null without a goal
  on_track: boolean | null; // null without a goal
  mix: Mix; // the mix behind this plan
  actions: PlanAction[];
  brings: number; // all actions together
  still_short: number | null; // part of the gap the plan cannot close
}
