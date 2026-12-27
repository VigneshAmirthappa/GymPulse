import { httpResource } from '@angular/common/http';
import { Component } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { Branch } from '../../../shared/interfaces/branch.interface';
import { BranchForm } from '../branch_form/branch_form.component';

// All branches of the gym, on the Settings page
@Component({
  imports: [BranchForm, MatButtonModule, MatCardModule, MatProgressBarModule],
  selector: 'app-branch-list',
  styleUrl: './branch_list.component.scss',
  templateUrl: './branch_list.component.html',
})
export class BranchList {
  branches = httpResource<Branch[]>(() => API_ENDPOINTS.branches);
}
