import { Component, inject, signal } from '@angular/core';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatSelectModule } from '@angular/material/select';
import { BranchPicker } from '../../shared/components/branch_picker/branch_picker.component';
import { Member } from '../../shared/interfaces/member.interface';
import { PickedBranch } from '../../shared/interfaces/picked_branch.interface';
import { Auth } from '../../shared/services/auth.service';
import { MemberList } from './member_list/member_list.component';

@Component({
  imports: [BranchPicker, MatFormFieldModule, MatSelectModule, MemberList],
  selector: 'app-members',
  styleUrl: './members.component.scss',
  templateUrl: './members.component.html',
})
export class Members {
  private auth = inject(Auth);

  // Selected branch; starts with the manager's own to avoid loading twice
  branch = signal<PickedBranch>({ id: this.auth.user()?.branch_id ?? null, name: '' });

  // Selected risk; null means any risk
  risk = signal<Member['churn_risk']>(null);
}
