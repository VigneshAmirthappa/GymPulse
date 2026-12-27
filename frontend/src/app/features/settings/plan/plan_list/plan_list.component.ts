import { HttpClient, httpResource } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../../shared/helpers/http.helper';
import { Plan } from '../../../../shared/interfaces/plan.interface';
import { RupeesPipe } from '../../../../shared/pipes/rupees.pipe';
import { PlanForm } from '../plan_form/plan_form.component';

// The membership plans, on the Settings page
@Component({
  imports: [MatButtonModule, MatCardModule, MatProgressBarModule, PlanForm, RupeesPipe],
  selector: 'app-plan-list',
  styleUrl: './plan_list.component.scss',
  templateUrl: './plan_list.component.html',
})
export class PlanList {
  private http = inject(HttpClient);

  // Also the plans that are switched off
  plans = httpResource<Plan[]>(() => {
    const httpRequest = { url: API_ENDPOINTS.plans, params: { include_inactive: true } };
    return httpRequest;
  });

  editedId = signal(0); // the plan being changed; 0 means none
  switching = signal(false); // true until the backend answers
  error = signal(''); // why the plan was not switched

  // Closes the form and shows the new values
  showChanged() {
    this.editedId.set(0);
    this.plans.reload();
  }

  // Switches a plan off, or on again
  async switchPlan(plan: Plan) {
    this.switching.set(true);
    this.error.set('');
    try {
      const change = { is_active: !plan.is_active };
      const httpRequest = this.http.patch<Plan>(API_ENDPOINTS.plan(plan.id), change);
      await firstValueFrom(httpRequest);
      this.plans.reload();
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not switch the plan. Please try again.'));
    } finally {
      this.switching.set(false);
    }
  }
}
