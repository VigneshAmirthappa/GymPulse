import { HttpClient } from '@angular/common/http';
import { Component, inject, input, linkedSignal, output, signal } from '@angular/core';
import { form, FormField, FormRoot, maxLength, pattern, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../shared/helpers/error_message.helper';
import { Branch } from '../../../shared/interfaces/branch.interface';
import { NewBranch } from '../../../shared/interfaces/new_branch.interface';

// Admin adds a branch, or changes one
@Component({
  imports: [FormField, FormRoot, MatButtonModule, MatFormFieldModule, MatInputModule],
  selector: 'app-branch-form',
  styleUrl: './branch_form.component.scss',
  templateUrl: './branch_form.component.html',
})
export class BranchForm {
  private http = inject(HttpClient);

  // The branch to change; null adds a new one
  oldBranch = input<Branch | null>(null);

  saved = output<void>(); // tells the list to load again
  cancelled = output<void>(); // tells the list to close this form

  // What the admin types; starts with the old name and city
  branch = linkedSignal<NewBranch>(() => ({
    name: this.oldBranch()?.name ?? '',
    city: this.oldBranch()?.city ?? '',
  }));

  message = signal(''); // shown after a branch was added
  error = signal(''); // why the branch was not saved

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
    const oldBranch = this.oldBranch();
    this.message.set('');
    this.error.set('');
    try {
      const httpRequest = oldBranch
        ? this.http.patch<Branch>(API_ENDPOINTS.branch(oldBranch.id), newBranch)
        : this.http.post<Branch>(API_ENDPOINTS.branches, newBranch);
      const result = await firstValueFrom(httpRequest);
      if (!oldBranch) {
        this.message.set(`${result.name} was added.`);
        this.branchForm().reset({ name: '', city: '' }); // ready for the next one
      }
      this.saved.emit();
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not save the branch. Please try again.'));
    }
  }
}
