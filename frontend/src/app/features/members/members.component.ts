import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { Auth } from '../../shared/services/auth.service';
import { MemberList } from './member_list/member_list.component';
import { MemberUpload } from './member_upload/member_upload.component';

@Component({
  imports: [MatButtonModule, MemberList, MemberUpload],
  selector: 'app-members',
  styleUrl: './members.component.scss',
  templateUrl: './members.component.html',
})
export class Members {
  // Manager's own branch, or null (all branches) for the admin
  branchId = inject(Auth).user()?.branch_id ?? null;

  // The upload part is hidden until the button is clicked
  uploadOpen = signal(false);

  toggleUpload() {
    this.uploadOpen.update((open) => !open);
  }
}
