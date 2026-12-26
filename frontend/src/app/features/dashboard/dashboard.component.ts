import { Component, inject, signal } from '@angular/core';
import { BranchPicker } from '../../shared/components/branch_picker/branch_picker.component';
import { PickedBranch } from '../../shared/interfaces/picked_branch.interface';
import { Auth } from '../../shared/services/auth.service';
import { KeyNumbers } from './key_numbers/key_numbers.component';
import { MemberTable } from './member_table/member_table.component';
import { RevenueForecast } from './revenue_forecast/revenue_forecast.component';
import { TargetPlanner } from './target_planner/target_planner.component';

@Component({
  imports: [BranchPicker, KeyNumbers, MemberTable, RevenueForecast, TargetPlanner],
  selector: 'app-dashboard',
  styleUrl: './dashboard.component.scss',
  templateUrl: './dashboard.component.html',
})
export class Dashboard {
  private auth = inject(Auth);

  // Selected branch; starts with the manager's own to avoid loading twice
  branch = signal<PickedBranch>({ id: this.auth.user()?.branch_id ?? null, name: '' });
}
