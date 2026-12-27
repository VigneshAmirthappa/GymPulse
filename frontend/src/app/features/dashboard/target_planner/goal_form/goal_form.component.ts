import { HttpClient } from '@angular/common/http';
import { Component, inject, input, linkedSignal, output } from '@angular/core';
import { form, FormField, FormRoot, max, min, required } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../../shared/constants/api_endpoints.constant';
import { NewGoal } from '../../../../shared/interfaces/dashboard.interface';

// Admin sets the goal of one branch for next quarter
@Component({
  imports: [FormField, FormRoot, MatButtonModule, MatFormFieldModule, MatInputModule],
  selector: 'app-goal-form',
  styleUrl: './goal_form.component.scss',
  templateUrl: './goal_form.component.html',
})
export class GoalForm {
  private http = inject(HttpClient);
  branchId = input.required<number>();
  saved = output<void>();
  // What the admin types; starts empty again when the branchId() changes
  goal = linkedSignal<NewGoal>(() => ({ branch_id: this.branchId(), target_amount: null }));

  // Shown under the form after saving; cleared when the branch changes
  message = linkedSignal(() => {
    this.branchId();
    return '';
  });

  // Form rules and submit action (Form should have a signal or linked signal as value)
  goalForm = form(
    this.goal,
    (field) => {
      required(field.target_amount, { message: 'Enter the goal' });
      min(field.target_amount, 1, { message: 'The goal must be more than 0' });
      max(field.target_amount, 99999999, { message: 'The goal is too big' });
    },
    { submission: { action: () => this.save() } },
  );

  private async save() {
    try {
      const httpRequest = this.http.put(API_ENDPOINTS.targets, this.goal());
      await firstValueFrom(httpRequest);
      this.message.set('Goal saved.');
      this.goalForm().reset({ branch_id: this.branchId(), target_amount: null });
      this.saved.emit();
    } catch {
      this.message.set('Could not save the goal. Please try again.');
    }
  }
}
