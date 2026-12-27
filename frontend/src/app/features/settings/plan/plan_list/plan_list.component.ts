import { httpResource } from '@angular/common/http';
import { Component, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { API_ENDPOINTS } from '../../../../shared/constants/api_endpoints.constant';
import { Plan } from '../../../../shared/interfaces/plan.interface';
import { RupeesPipe } from '../../../../shared/pipes/rupees.pipe';
import { PlanForm } from '../plan_form/plan_form.component';

// The membership plans on sale, on the Settings page
@Component({
  imports: [MatButtonModule, MatCardModule, MatProgressBarModule, PlanForm, RupeesPipe],
  selector: 'app-plan-list',
  styleUrl: './plan_list.component.scss',
  templateUrl: './plan_list.component.html',
})
export class PlanList {
  plans = httpResource<Plan[]>(() => API_ENDPOINTS.plans);

  editedId = signal(0); // the plan being changed; 0 means none

  // Closes the form and shows the new values
  showChanged() {
    this.editedId.set(0);
    this.plans.reload();
  }
}
