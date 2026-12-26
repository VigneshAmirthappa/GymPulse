import { DatePipe, PercentPipe } from '@angular/common';
import { httpResource } from '@angular/common/http';
import { Component, computed, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { RouterLink } from '@angular/router';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { Branch } from '../../../shared/interfaces/branch.interface';
import { Member } from '../../../shared/interfaces/member.interface';

// Title, empty text and backend filters of each table
const TABLES = {
  expiring: {
    title: 'Plan ends in the next 7 days',
    empty: 'No plan ends in the next 7 days.',
    filters: { expiring_in_days: 7, sort: 'expiry_date' }, // ends soonest first
  },
  high_risk: {
    title: 'Likely to leave',
    empty: 'No member is marked as high risk.',
    filters: { risk: 'high', active_only: true, sort: 'churn_score' }, // highest chance first
  },
};

// The 5 most urgent members; the dashboard shows it twice, once per kind
@Component({
  imports: [
    DatePipe,
    MatButtonModule,
    MatCardModule,
    MatProgressBarModule,
    PercentPipe,
    RouterLink,
  ],
  selector: 'app-member-table',
  styleUrl: './member_table.component.scss',
  templateUrl: './member_table.component.html',
})
export class MemberTable {
  kind = input.required<'expiring' | 'high_risk'>();
  branchId = input<number | null>(null); // null means all branches
  branches = input<Branch[]>([]); // to show branch names

  table = computed(() => TABLES[this.kind()]);

  // Loads again when branchId changes
  members = httpResource<Member[]>(() => {
    const branchId = this.branchId();
    const branch: Record<string, number> = branchId === null ? {} : { branch_id: branchId };
    return { url: API_ENDPOINTS.members, params: { ...branch, ...this.table().filters, limit: 5 } };
  });

  branchName(id: number) {
    return this.branches().find((branch) => branch.id === id)?.name ?? '';
  }
}
