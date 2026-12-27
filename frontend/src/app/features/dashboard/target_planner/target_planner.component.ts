import { DatePipe, DecimalPipe } from '@angular/common';
import { httpResource } from '@angular/common/http';
import { Component, inject, input, linkedSignal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { LEVER_NAMES } from '../../../shared/constants/lever_names.constant';
import { Mix } from '../../../shared/interfaces/mix.interface';
import { TargetPlanReply } from '../../../shared/interfaces/target_plan_reply.interface';
import { RupeesPipe } from '../../../shared/pipes/rupees.pipe';
import { Auth } from '../../../shared/services/auth.service';
import { GoalForm } from './goal_form/goal_form.component';
import { MixForm } from './mix_form/mix_form.component';

// Compares the goal with the forecast, and shows how to close the gap
@Component({
  imports: [
    DatePipe,
    DecimalPipe,
    GoalForm,
    MatButtonModule,
    MatCardModule,
    MatProgressBarModule,
    MixForm,
    RupeesPipe,
  ],
  selector: 'app-target-planner',
  styleUrl: './target_planner.component.scss',
  templateUrl: './target_planner.component.html',
})
export class TargetPlanner {
  auth = inject(Auth);
  branchId = input<number | null>(null); // null means all branches

  // Mix picked by the user; null (backend's own mix) again when the branch changes
  mix = linkedSignal<Mix | null>(() => {
    this.branchId();
    return null;
  });

  // Loads again when the branch or the mix changes
  plan = httpResource<TargetPlanReply>(() => {
    const branchId = this.branchId();
    if (branchId === null) return undefined; // goals are per branch, so no request
    const params = { branch_id: branchId, ...this.mix() };
    const httpRequest = { url: API_ENDPOINTS.targetPlan, params };
    return httpRequest;
  });

  leverNames = LEVER_NAMES;
}
