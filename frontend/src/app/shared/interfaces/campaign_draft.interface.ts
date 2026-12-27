// One message for one member, inside a campaign
export interface CampaignDraft {
  id: number;
  member_id: number;
  member_name: string;
  message: string;
  status: 'draft' | 'approved' | 'rejected' | 'sent';
  approved_by: number | null; // id of the user who approved it
}
