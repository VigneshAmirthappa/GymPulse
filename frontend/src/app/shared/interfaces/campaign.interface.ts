// What the messages suggest to the members
export type CampaignType = 'renewal' | 'pt' | 'upgrade';

// A group of messages, from backend/app/management/campaigns.py
export interface Campaign {
  id: number;
  branch_id: number;
  branch_name: string;
  campaign_type: CampaignType;
  status: 'draft' | 'approved' | 'sent'; // approved means every message is checked
  created_at: string;
  sent_at: string | null; // null means not sent yet
  drafts: CampaignDraft[];
}

// One message for one member, inside a campaign
export interface CampaignDraft {
  id: number;
  member_id: number;
  member_name: string;
  message: string;
  status: 'draft' | 'approved' | 'rejected' | 'sent';
  approved_by: number | null; // id of the user who approved it
}

// Reply of the AI team
export interface TeamResult {
  campaign_id: number | null; // null means nothing was saved
  answer: string;
}

// What a person changes in one message: the text or the decision
export interface DraftChange {
  message?: string;
  decision?: 'approved' | 'rejected';
}
