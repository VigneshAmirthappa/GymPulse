import { BadRow } from './upload_preview.interface';

// Result of saving a file, from backend/app/management/member_import.py
export interface UploadSaved {
  branch_id: number;
  file_name: string;
  saved_count: number;
  scored_count: number; // saved members that got a churn risk
  bad_count: number;
  bad_rows: BadRow[];
}
