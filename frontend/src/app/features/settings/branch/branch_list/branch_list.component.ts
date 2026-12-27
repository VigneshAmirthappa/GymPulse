import { HttpClient, httpResource } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../../shared/helpers/http.helper';
import { Branch } from '../../../../shared/interfaces/branch.interface';
import { BranchForm } from '../branch_form/branch_form.component';

// All branches of the gym, on the Settings page
@Component({
  imports: [BranchForm, MatButtonModule, MatCardModule, MatProgressBarModule],
  selector: 'app-branch-list',
  styleUrl: './branch_list.component.scss',
  templateUrl: './branch_list.component.html',
})
export class BranchList {
  private http = inject(HttpClient);

  branches = httpResource<Branch[]>(() => API_ENDPOINTS.branches);

  editedId = signal(0); // the branch being changed; 0 means none

  // The branch waiting for a "yes, delete"; branchId 0 means none
  confirming = signal({ branchId: 0, error: '' });
  deleting = signal(false); // true until the backend answers

  // Opens the form, and closes an open question
  edit(branch: Branch) {
    this.closeConfirm();
    this.editedId.set(branch.id);
  }

  // Closes the form and shows the new name
  showChanged() {
    this.editedId.set(0);
    this.branches.reload();
  }

  // Asks first, because this cannot be undone
  askToDelete(branch: Branch) {
    this.confirming.set({ branchId: branch.id, error: '' });
  }

  closeConfirm() {
    this.confirming.set({ branchId: 0, error: '' });
  }

  // The backend refuses when something still uses the branch
  async delete(branch: Branch) {
    this.deleting.set(true);
    try {
      const httpRequest = this.http.delete(API_ENDPOINTS.branch(branch.id));
      await firstValueFrom(httpRequest);
      this.closeConfirm();
      this.branches.reload();
    } catch (error) {
      const reason = errorMessage(error, 'Could not delete the branch. Please try again.');
      this.confirming.set({ branchId: branch.id, error: reason });
    } finally {
      this.deleting.set(false);
    }
  }
}
