// Start of every backend address
export const API_BASE = '/api';

// Backend addresses, grouped by page
export const API_ENDPOINTS = {
  // Login page
  login: `${API_BASE}/auth/login`,
  me: `${API_BASE}/auth/me`, // who am I?

  // Branch picker, also the Settings page
  branches: `${API_BASE}/branches`,
  branch: (branchId: number) => `${API_BASE}/branches/${branchId}`, // to change or delete one

  // Dashboard page
  keyNumbers: `${API_BASE}/dashboard/kpis`, // the 4 cards at the top
  revenueForecast: `${API_BASE}/forecast/revenue`, // the forecast chart
  targets: `${API_BASE}/targets`, // saving a goal
  targetPlan: `${API_BASE}/targets/plan`, // the target planner
  members: `${API_BASE}/members`, // also the Members page

  // AI Assistant page
  chatStream: `${API_BASE}/chat/stream`, // sends one message, returns each step and the answer

  // Campaigns page
  campaigns: `${API_BASE}/campaigns`, // the messages the AI wrote, newest first
  runTeam: `${API_BASE}/campaigns/run`, // asks the AI team to write messages
  // One message, to approve or reject it
  campaignDraft: (campaignId: number, draftId: number) =>
    `${API_BASE}/campaigns/${campaignId}/drafts/${draftId}`,
  // Notes that a person sent the approved messages
  campaignSent: (campaignId: number) => `${API_BASE}/campaigns/${campaignId}/sent`,

  // Settings page
  plans: `${API_BASE}/plans`, // the membership plans
  plan: (planId: number) => `${API_BASE}/plans/${planId}`, // to change one, or switch it off or on
  ptPackages: `${API_BASE}/pt-packages`, // the PT (personal training) packages
  ptPackage: (packageId: number) => `${API_BASE}/pt-packages/${packageId}`, // to change one, or switch it off or on
  checkMembersFile: `${API_BASE}/members/import/preview`, // checks a file, saves nothing
  saveMembersFile: `${API_BASE}/members/import`, // saves the good rows of a file
  checkPaymentsFile: `${API_BASE}/payments/import/preview`, // checks a file, saves nothing
  savePaymentsFile: `${API_BASE}/payments/import`, // saves the good rows of a file
  uploads: `${API_BASE}/uploads`, // the saved files of members or payments
  upload: (uploadId: number) => `${API_BASE}/uploads/${uploadId}`, // to delete one, with its rows
  rules: `${API_BASE}/rules`, // which rules PDF is in use, also to delete it
  uploadRules: `${API_BASE}/rules/upload`, // the gym rules PDF; replaces the old rules
};
