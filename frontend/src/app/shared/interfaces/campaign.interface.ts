import { CampaignDraft } from './campaign_draft.interface';

// A group of messages, from backend/app/management/campaigns.py
export interface Campaign {
  id: number;
  branch_id: number;
  branch_name: string;
  campaign_type: 'renewal' | 'pt' | 'upgrade';
  status: 'draft' | 'approved' | 'sent'; // approved means every message is checked
  created_at: string;
  sent_at: string | null; // null means not sent yet
  drafts: CampaignDraft[];
}
