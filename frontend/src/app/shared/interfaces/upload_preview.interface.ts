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
