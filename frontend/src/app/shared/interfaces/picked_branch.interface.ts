// Branch sent by the branch picker
export interface PickedBranch {
  id: number | null; // null means all branches
  name: string; // empty while loading
}
