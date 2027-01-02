import { HttpClient } from '@angular/common/http';
import { Component, computed, inject, input, resource } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { AgGridAngular } from 'ag-grid-angular';
import {
  CellStyleModule,
  ClientSideRowModelModule,
  ColDef,
  DateFilterModule,
  LocaleModule,
  PaginationModule,
  TextFilterModule,
} from 'ag-grid-community';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { Member } from '../../../shared/interfaces/member.interface';
import {
  activeFirst,
  differentBranches,
  differentRisks,
  memberColumns,
} from '../../../shared/helpers/member_columns.helper';

// Most members the backend sends in one reply
const PAGE_SIZE = 500;

// The table of members, with a filter under each heading
@Component({
  imports: [AgGridAngular, MatButtonModule, MatCardModule],
  selector: 'app-member-list',
  styleUrl: './member_list.component.scss',
  templateUrl: './member_list.component.html',
})
export class MemberList {
  private http = inject(HttpClient);

  branchId = input<number | null>(null); // null means all branches

  // Only the AG Grid parts we use, to keep the download small
  modules = [
    CellStyleModule,
    ClientSideRowModelModule,
    DateFilterModule,
    LocaleModule,
    PaginationModule,
    TextFilterModule,
  ];

  // Settings shared by all columns
  everyColumn: ColDef<Member> = {
    flex: 1, // share the width equally
    minWidth: 150,
    filter: true,
    floatingFilter: true, // filter box under each heading
    suppressFloatingFilterButton: true, // filter icon goes beside the heading, not the box
  };

  // Our own words instead of the AG Grid ones
  texts = {
    noRowsToShow: 'No members match these filters.',
    noMatchingRows: 'No members match these filters.',
  };

  // Loads every member of the branch
  members = resource({
    params: () => ({ branchId: this.branchId() }),
    loader: ({ params, abortSignal }) => this.loadAll(params.branchId, abortSignal),
  });

  // Empty until the members are loaded
  rows = computed(() => (this.members.hasValue() ? activeFirst(this.members.value()) : []));

  // Choices of the dropdowns under Branch and Risk
  branches = computed(() => differentBranches(this.rows()));
  risks = computed(() => differentRisks(this.rows()));

  columns = computed(() => memberColumns(this.branchId() === null, this.branches, this.risks));

  // Gets every member, because the table can filter only the rows it has
  private async loadAll(branchId: number | null, abortSignal: AbortSignal) {
    const branch: Record<string, number> = branchId === null ? {} : { branch_id: branchId };
    const everyone: Member[] = [];
    // Stops early when the page is closed
    while (!abortSignal.aborted) {
      // churn_score: most likely to leave first
      const pageParams = { sort: 'churn_score', limit: PAGE_SIZE, offset: everyone.length };
      const params = { ...branch, ...pageParams };
      const httpRequest = this.http.get<Member[]>(API_ENDPOINTS.members, { params });
      const page = await firstValueFrom(httpRequest);
      everyone.push(...page);
      if (page.length < PAGE_SIZE) break; // that was the last page
    }
    return everyone;
  }
}
