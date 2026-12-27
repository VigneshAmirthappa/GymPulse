// What a saved file has in it
export type UploadKind = 'members' | 'payments';

// One saved file, from backend/app/management/uploads.py
export interface SavedFile {
  id: number;
  kind: UploadKind;
  branch_id: number;
  branch_name: string;
  file_name: string;
  row_count: number; // how many rows were saved
  created_at: string;
}
