import { HttpClient } from '@angular/common/http';
import { Component, inject, input, linkedSignal, output, signal } from '@angular/core';
import {
  form,
  FormField,
  FormRoot,
  max,
  maxLength,
  min,
  pattern,
  required,
  validate,
} from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../../shared/helpers/http.helper';
import { NewPlan, Plan } from '../../../../shared/interfaces/plan.interface';

// An empty form; most plans have no freeze days
const EMPTY_PLAN: NewPlan = { name: '', duration_months: null, price: null, freeze_days: 0 };

// Admin adds a membership plan, or changes one
@Component({
  imports: [FormField, FormRoot, MatButtonModule, MatFormFieldModule, MatInputModule],
  selector: 'app-plan-form',
  styleUrl: './plan_form.component.scss',
  templateUrl: './plan_form.component.html',
})
export class PlanForm {
  private http = inject(HttpClient);

  // The plan to change; null adds a new one
  oldPlan = input<Plan | null>(null);

  saved = output<void>(); // tells the list to load again
  cancelled = output<void>(); // tells the list to close this form

  // What the admin types; starts with the old values
  plan = linkedSignal<NewPlan>(() => {
    const oldPlan = this.oldPlan();
    if (!oldPlan) return EMPTY_PLAN;
    const { name, duration_months, price, freeze_days } = oldPlan;
    return { name, duration_months, price: Number(price), freeze_days }; // "5500.00" becomes 5500
  });

  message = signal(''); // shown after a plan was added
  error = signal(''); // why the plan was not saved

  // Form rules and submit action
  planForm = form(
    this.plan,
    (field) => {
      required(field.name, { message: 'Enter the name' });
      pattern(field.name, /\S/, { message: 'Enter the name' }); // not only spaces
      maxLength(field.name, 100);

      required(field.duration_months, { message: 'Enter the length' });
      min(field.duration_months, 1, { message: 'At least 1 month' });
      max(field.duration_months, 60, { message: 'At most 60 months' });

      required(field.price, { message: 'Enter the price' });
      min(field.price, 0, { message: 'At least ₹0' });
      max(field.price, 99999999, { message: 'The price is too big' });

      required(field.freeze_days, { message: 'Enter the days, or 0' });
      min(field.freeze_days, 0, { message: 'At least 0 days' });
      max(field.freeze_days, 365, { message: 'At most 365 days' });

      // Our own rule: no decimals, such as 1.5 months
      for (const box of [field.duration_months, field.price, field.freeze_days]) {
        validate(box, ({ value }) =>
          Number.isInteger(value() ?? 0)
            ? undefined
            : { kind: 'whole', message: 'Use a whole number' },
        );
      }
    },
    { submission: { action: () => this.save() } },
  );

  private async save() {
    const newPlan = { ...this.plan(), name: this.plan().name.trim() };
    const oldPlan = this.oldPlan();
    this.message.set('');
    this.error.set('');
    try {
      const httpRequest = oldPlan
        ? this.http.patch<Plan>(API_ENDPOINTS.plan(oldPlan.id), newPlan)
        : this.http.post<Plan>(API_ENDPOINTS.plans, newPlan);
      const result = await firstValueFrom(httpRequest);
      if (!oldPlan) {
        this.message.set(`${result.name} was added.`);
        this.planForm().reset(EMPTY_PLAN); // ready for the next one
      }
      this.saved.emit();
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not save the plan. Please try again.'));
    }
  }
}
