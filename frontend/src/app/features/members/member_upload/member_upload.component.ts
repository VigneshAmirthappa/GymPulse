import { DatePipe } from '@angular/common';
import { HttpErrorResponse, httpResource } from '@angular/common/http';
import { Component, computed, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { BranchPicker } from '../../../shared/components/branch_picker/branch_picker.component';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { UploadPreview } from '../../../shared/interfaces/upload_preview.interface';
import { Auth } from '../../../shared/services/auth.service';

// Checks a file of new members and shows the good and bad rows; saves nothing
@Component({
  imports: [BranchPicker, DatePipe, MatButtonModule, MatCardModule, MatProgressBarModule],
  selector: 'app-member-upload',
  styleUrl: './member_upload.component.scss',
  templateUrl: './member_upload.component.html',
})
export class MemberUpload {
  private user = inject(Auth).user();
  isAdmin = this.user?.role === 'admin';

  // Branch that gets the members; the admin must pick one
  branchId = signal<number | null>(this.user?.branch_id ?? null);

  // The chosen file; null until one is chosen
  file = signal<File | null>(null);

  // Sends the file to be checked; runs again when the file or branch changes
  preview = httpResource<UploadPreview>(() => {
    const file = this.file();
    const branchId = this.branchId();
    if (!file || branchId === null) return undefined; // not ready: send nothing

    const body = new FormData(); // the way to send a file
    body.append('file', file);
    body.append('branch_id', String(branchId));
    return { url: API_ENDPOINTS.checkMembersFile, method: 'POST', body };
  });

  // The backend says what is wrong with the file, such as a wrong file type
  errorMessage = computed(() => {
    const error = this.preview.error();
    if (!error) return '';
    const reason = error instanceof HttpErrorResponse ? error.error?.detail : null;
    return typeof reason === 'string' ? reason : 'Could not check the file.';
  });

  chooseFile(event: Event) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) this.file.set(file);
    input.value = ''; // so the same file can be chosen again after fixing it
  }
}
