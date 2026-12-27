// Reply from backend/app/management/setup.py
export interface Plan {
  id: number;
  name: string;
  duration_months: number;
  price: string; // rupees as text, such as "5500.00"
  freeze_days: number; // days a member can pause the plan
  is_active: boolean; // false means it is no longer sold
}

// What the admin types to add or change a plan; null means the box is empty
export interface NewPlan {
  name: string;
  duration_months: number | null;
  price: number | null;
  freeze_days: number | null;
}
