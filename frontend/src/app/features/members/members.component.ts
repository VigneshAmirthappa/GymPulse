import { Component, inject } from '@angular/core';
import { Auth } from '../../shared/services/auth.service';
import { MemberList } from './member_list/member_list.component';

@Component({
  imports: [MemberList],
  selector: 'app-members',
  styleUrl: './members.component.scss',
  templateUrl: './members.component.html',
})
export class Members {
  // Manager's own branch, or null (all branches) for the admin
  branchId = inject(Auth).user()?.branch_id ?? null;
}
