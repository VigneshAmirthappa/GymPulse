import { DatePipe } from '@angular/common';
import { HttpClient, httpResource } from '@angular/common/http';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { BranchPicker } from '../../shared/components/branch_picker/branch_picker.component';
import { API_ENDPOINTS } from '../../shared/constants/api_endpoints.constant';
import { CAMPAIGN_STATUSES, CAMPAIGN_TYPES } from '../../shared/constants/campaign_names.constant';
import { branchRequest } from '../../shared/helpers/branch_request.helper';
import { errorMessage } from '../../shared/helpers/error_message.helper';
import { Campaign } from '../../shared/interfaces/campaign.interface';
import { CampaignDraft } from '../../shared/interfaces/campaign_draft.interface';
import { PickedBranch } from '../../shared/interfaces/picked_branch.interface';
import { Auth } from '../../shared/services/auth.service';

// The messages the AI wrote, for a person to check
@Component({
  imports: [
    BranchPicker,
    DatePipe,
    MatButtonModule,
    MatCardModule,
    MatIconModule,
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
  campaigns = httpResource<Campaign[]>(() =>
    branchRequest(API_ENDPOINTS.campaigns, this.branchId()),
  );

  saving = signal(false); // true until the backend answers
  failed = signal({ draftId: 0, reason: '' }); // the message that was not saved, and why

  // Status in the blue heading: approved only when every message is approved
  headingStatus(campaign: Campaign) {
    if (campaign.status === 'sent') return 'sent';
    const allApproved = campaign.drafts.every((draft) => draft.status === 'approved');
    return campaign.status === 'approved' && allApproved ? 'approved' : 'draft';
  }

  // Approves or rejects one message
  async decide(campaign: Campaign, draft: CampaignDraft, decision: 'approved' | 'rejected') {
    const url = API_ENDPOINTS.campaignDraft(campaign.id, draft.id);
    this.failed.set({ draftId: 0, reason: '' });
    this.saving.set(true);
    try {
      const changed = await firstValueFrom(this.http.patch<Campaign>(url, { decision }));
      this.showChanged(changed);
    } catch (error) {
      const reason = errorMessage(error, 'Could not save your decision. Please try again.');
      this.failed.set({ draftId: draft.id, reason });
    } finally {
      this.saving.set(false);
    }
  }

  // Swaps one campaign in the list, without loading the list again
  private showChanged(changed: Campaign) {
    if (!this.campaigns.hasValue()) return; // another branch is loading
    const list = this.campaigns.value();
    this.campaigns.set(list.map((old) => (old.id === changed.id ? changed : old)));
  }
}
