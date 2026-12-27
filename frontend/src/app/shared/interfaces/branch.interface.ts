// Reply from backend/app/management/setup.py
export interface Branch {
  id: number;
  name: string;
  city: string | null;
}

// What the admin types to add or change a branch
export interface NewBranch {
  name: string;
  city: string; // can be left empty
}

// Branch sent by the branch picker
export interface PickedBranch {
  id: number | null; // null means all branches
  name: string; // empty while loading
}
