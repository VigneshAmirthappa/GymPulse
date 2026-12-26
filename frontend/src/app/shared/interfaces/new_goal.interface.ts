// Sent to backend/app/ml/planner.py to save a goal
export interface NewGoal {
  branch_id: number;
  target_amount: number | null; // null while the box is empty
}
