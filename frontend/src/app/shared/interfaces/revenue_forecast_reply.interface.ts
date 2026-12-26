// What the backend sends. See backend/app/ml/forecast.py

// One month: the most likely amount in rupees, and the lowest and highest we expect
export interface ForecastMonth {
  month: string; // such as "2027-01"
  guess: number;
  low: number;
  high: number;
}

export interface RevenueForecastReply {
  branch_name: string; // "All branches" for the whole gym
  range_chance: number; // 0.8 means the real amount should fall in the range 8 times in 10
  months: ForecastMonth[]; // always ends with the last month of the next quarter
  next_quarter: { start: string; guess: number; low: number; high: number };
}
