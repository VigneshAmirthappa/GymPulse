import { HttpClient } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../shared/helpers/http.helper';
import { RulesSaved } from '../../../shared/interfaces/rules.interface';

// Admin uploads the gym rules PDF, which the AI Assistant answers from
@Component({
  imports: [MatButtonModule, MatCardModule, MatProgressBarModule],
  selector: 'app-rules-upload',
  styleUrl: './rules_upload.component.scss',
  templateUrl: './rules_upload.component.html',
})
export class RulesUpload {
  private http = inject(HttpClient);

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
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not upload the rules. Please try again.'));
    } finally {
      this.uploading.set(false);
    }
  }
}
