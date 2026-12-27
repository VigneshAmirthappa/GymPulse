// Reply from backend/app/management/setup.py; PT means personal training
export interface PtPackage {
  id: number;
  name: string;
  sessions: number; // how many times the member trains with the trainer
  price: string; // rupees as text, such as "8000.00"
  is_active: boolean; // false means it is no longer sold
}

// What the admin types to add or change a package; null means the box is empty
export interface NewPtPackage {
  name: string;
  sessions: number | null;
  price: number | null;
}
