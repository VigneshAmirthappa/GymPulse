import { Signal } from '@angular/core';
import { FloatingFilterDisplayParams, TextFilterModel } from 'ag-grid-community';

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

// Result of checking a file, from backend/app/management/member_import.py
export interface UploadPreview {
  branch_id: number;
  file_name: string;
  total_rows: number;
  good_count: number;
  bad_count: number;
  ignored_columns: string[]; // headings the backend does not know
  good_rows: GoodRow[];
  bad_rows: BadRow[];
}

// A row that can be saved
export interface GoodRow {
  row: number; // row number in the file; the headings are row 1
  full_name: string;
  phone: string | null;
  email: string | null;
  join_date: string; // such as "2026-12-20"
  expiry_date: string;
  plan: string | null;
  last_visit_date: string | null;
}

// A row that cannot be saved, and why
export interface BadRow {
  row: number;
  problems: string[];
}

// Result of saving a file, from backend/app/management/member_import.py
export interface UploadSaved {
  branch_id: number;
  file_name: string;
  saved_count: number;
  scored_count: number; // saved members that got a churn risk
  bad_count: number;
  bad_rows: BadRow[];
}

// What each column tells the dropdown
export interface ChoiceFilterSettings {
  label: string; // read aloud by screen readers
  anyText: string; // first choice, which removes the filter
  values: Signal<(string | null)[]>; // every different value in the column
  textOf: (value: string | null) => string; // how a value is shown
}

// What AG Grid gives us, plus our own settings
export type ChoiceFilterParams = FloatingFilterDisplayParams<unknown, unknown, TextFilterModel> &
  ChoiceFilterSettings;
