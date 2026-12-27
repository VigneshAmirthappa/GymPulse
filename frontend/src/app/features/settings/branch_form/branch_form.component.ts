import { HttpClient } from '@angular/common/http';
import { Component, inject, output, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, pattern, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../shared/helpers/error_message.helper';
import { Branch } from '../../../shared/interfaces/branch.interface';
import { NewBranch } from '../../../shared/interfaces/new_branch.interface';

// Admin adds a branch
@Component({
  imports: [FormField, FormRoot, MatButtonModule, MatFormFieldModule, MatInputModule],
  selector: 'app-branch-form',
  styleUrl: './branch_form.component.scss',
  templateUrl: './branch_form.component.html',
})
export class BranchForm {
  private http = inject(HttpClient);

  // Tells the list to load again
  saved = output<void>();

  // What the admin types
  branch = signal<NewBranch>({ name: '', city: '' });

  message = signal(''); // shown after a branch was added
  error = signal(''); // why the branch was not added

  // Form rules and submit action
  branchForm = form(
    this.branch,
    (field) => {
      required(field.name, { message: 'Enter the name' });
      pattern(field.name, /\S/, { message: 'Enter the name' }); // not only spaces
      maxLength(field.name, 100);
      maxLength(field.city, 100);
    },
    { submission: { action: () => this.save() } },
  );

  private async save() {
    const { name, city } = this.branch();
    const newBranch = { name: name.trim(), city: city.trim() || null }; // null means no city
    this.message.set('');
    this.error.set('');
    try {
      const httpRequest = this.http.post<Branch>(API_ENDPOINTS.branches, newBranch);
      const added = await firstValueFrom(httpRequest);
      this.message.set(`${added.name} was added.`);
      this.branchForm().reset({ name: '', city: '' });
      this.saved.emit();
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not add the branch. Please try again.'));
    }
  }
}
