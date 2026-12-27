import { DatePipe } from '@angular/common';
import { HttpClient, httpResource } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../shared/helpers/http.helper';
import { RulesFile, RulesSaved } from '../../../shared/interfaces/rules.interface';

// Admin uploads the gym rules PDF, which the AI Assistant answers from
@Component({
  imports: [DatePipe, MatButtonModule, MatCardModule, MatIconModule, MatProgressBarModule],
  selector: 'app-rules-upload',
  styleUrl: './rules_upload.component.scss',
  templateUrl: './rules_upload.component.html',
})
export class RulesUpload {
  private http = inject(HttpClient);

  // The PDF in use; null when there is none
  savedFile = httpResource<RulesFile | null>(() => API_ENDPOINTS.rules);

  asking = signal(false); // true while we ask "are you sure?"
  deleting = signal(false); // true until the backend answers

  file = signal<File | null>(null); // the chosen PDF; null until one is chosen
  uploading = signal(false); // true until the backend answers
  result = signal<RulesSaved | null>(null); // what the backend found in the PDF
  error = signal(''); // why the rules were not saved

  chooseFile(event: Event) {
    const input = event.target as HTMLInputElement;
    const file = input.files?.[0];
    input.value = ''; // so the same file can be chosen again after fixing it
    if (!file) return;
    this.file.set(file);
    this.result.set(null);
    this.error.set('');
  }

  // Sends the PDF; it replaces the old rules
  async upload(file: File) {
    this.uploading.set(true);
    this.error.set('');
    try {
      const body = new FormData(); // the way to send a file
      body.append('file', file);
      const httpRequest = this.http.post<RulesSaved>(API_ENDPOINTS.uploadRules, body);
      this.result.set(await firstValueFrom(httpRequest));
      this.file.set(null); // done with this file
      this.savedFile.reload(); // show the new name
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not upload the rules. Please try again.'));
    } finally {
      this.uploading.set(false);
    }
  }

  // Deletes the rules; the AI Assistant then has none to answer from
  async delete() {
    this.deleting.set(true);
    this.error.set('');
    try {
      const httpRequest = this.http.delete(API_ENDPOINTS.rules);
      await firstValueFrom(httpRequest);
      this.result.set(null);
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not delete the rules. Please try again.'));
    } finally {
      this.asking.set(false);
      this.deleting.set(false);
      this.savedFile.reload();
    }
  }
}
