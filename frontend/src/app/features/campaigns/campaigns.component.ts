import { DatePipe } from '@angular/common';
import { HttpClient, httpResource } from '@angular/common/http';
import { Component, computed, inject, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, readonly } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatIconModule } from '@angular/material/icon';
import { MatInputModule } from '@angular/material/input';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { BranchPicker } from '../../shared/components/branch_picker/branch_picker.component';
import { API_ENDPOINTS } from '../../shared/constants/api_endpoints.constant';
import { CAMPAIGN_STATUSES, CAMPAIGN_TYPES } from '../../shared/constants/campaign_names.constant';
import { branchRequest } from '../../shared/helpers/branch_request.helper';
import { errorMessage } from '../../shared/helpers/error_message.helper';
import { Campaign } from '../../shared/interfaces/campaign.interface';
import { CampaignDraft } from '../../shared/interfaces/campaign_draft.interface';
import { DraftChange } from '../../shared/interfaces/draft_change.interface';
import { PickedBranch } from '../../shared/interfaces/picked_branch.interface';
import { Auth } from '../../shared/services/auth.service';

// The messages the AI wrote, for a person to check
@Component({
  imports: [
    BranchPicker,
    DatePipe,
    FormField,
    FormRoot,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatIconModule,
    MatInputModule,
    MatProgressBarModule,
  ],
  selector: 'app-campaigns',
  styleUrl: './campaigns.component.scss',
  templateUrl: './campaigns.component.html',
})
export class Campaigns {
  private auth = inject(Auth);
  private http = inject(HttpClient);

  // Words shown for each type and status
  types = CAMPAIGN_TYPES;
  statuses = CAMPAIGN_STATUSES;

  // Selected branch; starts with the manager's own to avoid loading twice
  branch = signal<PickedBranch>({ id: this.auth.user()?.branch_id ?? null, name: '' });

  // Only the id, so a new name alone does not load the list again
  branchId = computed(() => this.branch().id);

  // The newest 20 campaigns; loads again when branchId changes
  campaigns = httpResource<Campaign[]>(() => {
    const httpRequest = branchRequest(API_ENDPOINTS.campaigns, this.branchId());
    return httpRequest;
  });

  saving = signal(false); // true until the backend answers
  failed = signal({ draftId: 0, reason: '' }); // the message that was not saved, and why

  // The message in the text box; draftId 0 means the box is closed
  edited = signal({ campaignId: 0, draftId: 0, message: '' });

  // Form rules and submit action
  editForm = form(
    this.edited,
    (field) => {
      maxLength(field.message, 1000); // the backend stops longer messages
      readonly(field.message, { when: () => this.saving() }); // no typing while saving
    },
    { submission: { action: () => this.saveMessage() } },
  );

  // The campaign waiting for a "yes, I sent them"; campaignId 0 means none
  confirming = signal({ campaignId: 0, error: '' });

  // Status in the blue heading: approved only when every message is approved
  headingStatus(campaign: Campaign) {
    if (campaign.status === 'sent') return 'sent';
    const allApproved = campaign.drafts.every((draft) => draft.status === 'approved');
    return campaign.status === 'approved' && allApproved ? 'approved' : 'draft';
  }

  // How many messages the person has to send
  approvedCount(campaign: Campaign) {
    return campaign.drafts.filter((draft) => draft.status === 'approved').length;
  }

  // Asks first, because this cannot be undone
  askIfSent(campaign: Campaign) {
    this.confirming.set({ campaignId: campaign.id, error: '' });
  }

  closeConfirm() {
    this.confirming.set({ campaignId: 0, error: '' });
  }

  // Notes the approved messages as sent; GymPulse itself sends nothing
  async markAsSent(campaign: Campaign) {
    const url = API_ENDPOINTS.campaignSent(campaign.id);
    this.saving.set(true);
    try {
      const httpRequest = this.http.post<Campaign>(url, null);
      const changed = await firstValueFrom(httpRequest);
      this.showChanged(changed);
      this.closeConfirm();
    } catch (error) {
      const reason = errorMessage(error, 'Could not mark it as sent. Please try again.');
      this.confirming.set({ campaignId: campaign.id, error: reason });
    } finally {
      this.saving.set(false);
    }
  }

  // Approves or rejects one message
  async decide(campaign: Campaign, draft: CampaignDraft, decision: 'approved' | 'rejected') {
    await this.save(campaign.id, draft.id, { decision });
  }

  // Opens the text box, filled with the message as it is now
  edit(campaign: Campaign, draft: CampaignDraft) {
    this.failed.set({ draftId: 0, reason: '' });
    this.edited.set({ campaignId: campaign.id, draftId: draft.id, message: draft.message });
  }

  // Closes the text box; a text that was not saved is lost
  closeEdit() {
    this.failed.set({ draftId: 0, reason: '' });
    this.edited.set({ campaignId: 0, draftId: 0, message: '' });
  }

  private async saveMessage() {
    const { campaignId, draftId, message } = this.edited();
    const isSaved = await this.save(campaignId, draftId, { message: message.trim() });
    if (isSaved) this.closeEdit(); // if not saved, the box stays open with the text
  }

  // Sends one change to the backend; returns true when it was saved
  private async save(campaignId: number, draftId: number, change: DraftChange) {
    const url = API_ENDPOINTS.campaignDraft(campaignId, draftId);
    this.failed.set({ draftId: 0, reason: '' });
    this.saving.set(true);
    try {
      const httpRequest = this.http.patch<Campaign>(url, change);
      const changed = await firstValueFrom(httpRequest);
      this.showChanged(changed);
      return true;
    } catch (error) {
      const reason = errorMessage(error, 'Could not save your change. Please try again.');
      this.failed.set({ draftId, reason });
      return false;
    } finally {
      this.saving.set(false);
    }
  }

  // Swaps one campaign in the list, without loading the list again
  private showChanged(changed: Campaign) {
    if (!this.campaigns.hasValue()) return;
    const list = this.campaigns.value();
    this.campaigns.set(list.map((old) => (old.id === changed.id ? changed : old)));
  }
}
