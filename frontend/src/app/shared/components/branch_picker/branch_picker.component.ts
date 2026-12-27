import { httpResource } from '@angular/common/http';
import { Component, computed, effect, inject, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { API_ENDPOINTS } from '../../constants/api_endpoints.constant';
import { Branch } from '../../interfaces/branch.interface';
import { PickedBranch } from '../../interfaces/picked_branch.interface';
import { Auth } from '../../services/auth.service';

// Admin picks a branch; a manager sees no list, only their branch name is sent
@Component({
  imports: [MatButtonModule, MatFormFieldModule, MatSelectModule],
  selector: 'app-branch-picker',
  styleUrl: './branch_picker.component.scss',
  templateUrl: './branch_picker.component.html',
})
export class BranchPicker {
  auth = inject(Auth);

  branches = httpResource<Branch[]>(() => API_ENDPOINTS.branches);

  // Manager's own branch, or null (all branches) for the admin
  branchId = signal<number | null>(this.auth.user()?.branch_id ?? null);

  // Name of the selected branch
  branchName = computed(() => {
    if (this.branchId() === null) return 'All branches';
    if (!this.branches.hasValue()) return ''; // still loading
    return this.branches.value().find((branch) => branch.id === this.branchId())?.name ?? '';
  });

  // Sends the selected branch to the parent with effect()
  picked = output<PickedBranch>();

  constructor() {
    // Runs at the start and whenever the id or name changes
    effect(() => this.picked.emit({ id: this.branchId(), name: this.branchName() }));
  }
}
