// What a person changes in one message: the text or the decision
export interface DraftChange {
  message?: string;
  decision?: 'approved' | 'rejected';
}
