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
