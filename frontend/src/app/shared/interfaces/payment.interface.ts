import { BadRow } from './member.interface';

// Result of checking or saving a file, from backend/app/management/payment_import.py
export interface PaymentUploadResult {
  branch_id: number;
  file_name: string;
  total_rows: number;
  good_count: number;
  bad_count: number;
  ignored_columns: string[]; // headings the backend does not know
  good_rows: GoodPayment[];
  bad_rows: BadRow[];
  renewed_members: RenewedMember[]; // members who get a later end date
}

// A payment that can be saved
export interface GoodPayment {
  row: number; // row number in the file; the headings are row 1
  member_id: number;
  member_name: string;
  paid_on: string; // such as "2026-12-20"
  amount: string; // such as "2000.00"
  kind: 'membership' | 'pt';
  item_id: number;
  item: string; // name of the plan or PT package
}

// A member whose plan end date moves
export interface RenewedMember {
  member_id: number;
  member_name: string;
  old_expiry_date: string;
  new_expiry_date: string;
}
