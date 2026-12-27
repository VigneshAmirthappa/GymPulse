import { DatePipe, TitleCasePipe } from '@angular/common';
import { httpResource } from '@angular/common/http';
import { Component, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { Member } from '../../../shared/interfaces/member.interface';

// The table of members that match the filters
@Component({
  imports: [DatePipe, MatButtonModule, MatCardModule, MatProgressBarModule, TitleCasePipe],
  selector: 'app-member-list',
  styleUrl: './member_list.component.scss',
  templateUrl: './member_list.component.html',
})
export class MemberList {
  branchId = input<number | null>(null); // null means all branches
  risk = input<Member['churn_risk']>(null); // null means any risk

  // Loads again when the branch or the risk changes
  members = httpResource<Member[]>(() => {
    const branchId = this.branchId();
    const risk = this.risk();

    // Only the filters that are selected go into the address
    const filters: Record<string, string | number> = { limit: 50 };
    if (branchId !== null) filters['branch_id'] = branchId;
    if (risk !== null) filters['risk'] = risk;
    return { url: API_ENDPOINTS.members, params: filters };
  });
}
