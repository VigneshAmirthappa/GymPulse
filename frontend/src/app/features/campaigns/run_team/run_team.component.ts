import { HttpClient } from '@angular/common/http';
import { Component, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { MatSelectModule } from '@angular/material/select';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { CAMPAIGN_TYPES } from '../../../shared/constants/campaign_names.constant';
import { errorMessage } from '../../../shared/helpers/http.helper';
import { PickedBranch } from '../../../shared/interfaces/branch.interface';
import { CampaignType, TeamResult } from '../../../shared/interfaces/campaign.interface';

// Asks the AI team to write messages for the selected branch
@Component({
  imports: [
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatProgressBarModule,
    MatSelectModule,
  ],
  selector: 'app-run-team',
  styleUrl: './run_team.component.scss',
  templateUrl: './run_team.component.html',
})
export class RunTeam {
  private http = inject(HttpClient);

  branch = input.required<PickedBranch>(); // from the Campaigns page
  saved = output(); // tells the Campaigns page to load the list again

  // Words shown for each type
  types = CAMPAIGN_TYPES;
  typeNames: CampaignType[] = ['renewal', 'pt', 'upgrade'];

  type = signal<CampaignType>('renewal'); // the selected type
  running = signal(false); // true until the team is done
  result = signal(''); // what the team did
  error = signal(''); // why the team could not run

  async run(branchId: number) {
    const branchName = this.branch().name; // another branch can be picked while waiting
    this.running.set(true);
    this.result.set('');
    this.error.set('');
    try {
      const body = { branch_id: branchId, campaign_type: this.type() };
      const httpRequest = this.http.post<TeamResult>(API_ENDPOINTS.runTeam, body);
      const reply = await firstValueFrom(httpRequest);
      if (reply.campaign_id === null) {
        this.result.set(reply.answer); // such as "no members found"
      } else {
        this.result.set(`New messages for ${branchName} are ready to check.`);
        this.saved.emit();
      }
    } catch (error) {
      this.error.set(errorMessage(error, 'The AI team could not finish. Please try again.'));
    } finally {
      this.running.set(false);
    }
  }
}
