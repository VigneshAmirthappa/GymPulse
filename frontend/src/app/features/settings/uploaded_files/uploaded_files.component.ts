import { DatePipe } from '@angular/common';
import { HttpClient, httpResource } from '@angular/common/http';
import { Component, inject, input, output, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../shared/helpers/http.helper';
import { SavedFile, UploadKind } from '../../../shared/interfaces/upload.interface';

// Lists the saved files of members or payments; each can be deleted
@Component({
  imports: [DatePipe, MatButtonModule, MatIconModule],
  selector: 'app-uploaded-files',
  styleUrl: './uploaded_files.component.scss',
  templateUrl: './uploaded_files.component.html',
})
export class UploadedFiles {
  private http = inject(HttpClient);

  kind = input.required<UploadKind>();
  deleted = output<void>(); // tells the card that rows are gone

  files = httpResource<SavedFile[]>(() => {
    const httpRequest = { url: API_ENDPOINTS.uploads, params: { kind: this.kind() } };
    return httpRequest;
  });

  askedId = signal(0); // the file we ask "are you sure?" about; 0 means none
  deleting = signal(false); // true until the backend answers
  message = signal(''); // shown after a file was deleted
  error = signal(''); // why the file was not deleted

  // First click: only asks
  ask(file: SavedFile) {
    this.askedId.set(file.id);
    this.message.set('');
    this.error.set('');
  }

  // Second click: deletes the file and its rows from the database
  async delete(file: SavedFile) {
    this.deleting.set(true);
    try {
      const httpRequest = this.http.delete(API_ENDPOINTS.upload(file.id));
      await firstValueFrom(httpRequest);
      this.message.set(`${file.file_name} and its ${this.kind()} were deleted.`);
      this.deleted.emit();
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not delete the file. Please try again.'));
    } finally {
      this.askedId.set(0);
      this.deleting.set(false);
      this.files.reload();
    }
  }
}
