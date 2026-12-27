import { DatePipe } from '@angular/common';
import { HttpClient, httpResource } from '@angular/common/http';
import { Component, computed, inject, linkedSignal, signal, viewChild } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { BranchPicker } from '../../../shared/components/branch_picker/branch_picker.component';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../shared/helpers/http.helper';
import { PaymentUploadResult } from '../../../shared/interfaces/payment.interface';
import { RupeesPipe } from '../../../shared/pipes/rupees.pipe';
import { Auth } from '../../../shared/services/auth.service';
import { UploadedFiles } from '../uploaded_files/uploaded_files.component';

// Checks a file of payments, shows the good and bad rows, then saves the good ones
@Component({
  imports: [
    BranchPicker,
    DatePipe,
    MatButtonModule,
    MatCardModule,
    MatProgressBarModule,
    RupeesPipe,
    UploadedFiles,
  ],
  selector: 'app-payment-upload',
  styleUrl: './payment_upload.component.scss',
  templateUrl: './payment_upload.component.html',
})
export class PaymentUpload {
  private http = inject(HttpClient);
  private user = inject(Auth).user();
  isAdmin = this.user?.role === 'admin';

  // Branch that gets the payments; the admin must pick one
  branchId = signal<number | null>(this.user?.branch_id ?? null);

  // The chosen file; null until one is chosen
  file = signal<File | null>(null);

  private savedFiles = viewChild.required(UploadedFiles); // the list below the form

  saving = signal(false); // true while the backend is saving

  // What we send, for checking and for saving; null until all is chosen
  private body = computed(() => {
    const file = this.file();
    const branchId = this.branchId();
    if (!file || branchId === null) return null;

    const body = new FormData(); // the way to send a file
    body.append('file', file);
    body.append('branch_id', String(branchId));
    return body;
  });

  // Sends the file to be checked; runs again when the file or branch changes
  preview = httpResource<PaymentUploadResult>(() => {
    const body = this.body();
    if (!body) return undefined; // not ready: send nothing
    const httpRequest = { url: API_ENDPOINTS.checkPaymentsFile, method: 'POST', body };
    return httpRequest;
  });

  // The backend says what is wrong with the file, such as a wrong file type
  checkError = computed(() => {
    const error = this.preview.error();
    return error ? errorMessage(error, 'Could not check the file.') : '';
  });

  // Shown after saving; cleared when another file or branch is chosen
  savedMessage = linkedSignal({ source: this.body, computation: () => '' });
  saveError = linkedSignal({ source: this.body, computation: () => '' });

  chooseFile(event: Event) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    if (file) this.file.set(file);
    input.value = ''; // so the same file can be chosen again after fixing it
  }

  // Saves the good rows; the backend checks the file again first
  async save() {
    this.saving.set(true);
    this.saveError.set('');
    try {
      const httpRequest = this.http.post<PaymentUploadResult>(
        API_ENDPOINTS.savePaymentsFile,
        this.body(),
      );
      const result = await firstValueFrom(httpRequest);
      this.file.set(null); // done with this file
      this.savedFiles().files.reload(); // show the new file in the list
      this.savedMessage.set(
        `Payments saved: ${result.good_count}. Rows not saved: ${result.bad_count}.`,
      );
    } catch (error) {
      this.saveError.set(errorMessage(error, 'Could not save the payments. Please try again.'));
    } finally {
      this.saving.set(false);
    }
  }
}
