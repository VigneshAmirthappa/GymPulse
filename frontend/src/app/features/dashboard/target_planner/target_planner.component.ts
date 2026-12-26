import { DatePipe, DecimalPipe } from '@angular/common';
import { httpResource } from '@angular/common/http';
import { Component, inject, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { branchRequest } from '../../../shared/helpers/branch_request.helper';
import { TargetPlanReply } from '../../../shared/interfaces/target_plan_reply.interface';
import { RupeesPipe } from '../../../shared/pipes/rupees.pipe';
import { Auth } from '../../../shared/services/auth.service';
import { GoalForm } from './goal_form/goal_form.component';

// Compares the goal with the forecast, and shows how to close the gap
@Component({
  imports: [
    DatePipe,
    DecimalPipe,
    GoalForm,
    MatButtonModule,
    MatCardModule,
    MatProgressBarModule,
    RupeesPipe,
  ],
  selector: 'app-target-planner',
  styleUrl: './target_planner.component.scss',
  templateUrl: './target_planner.component.html',
})
export class TargetPlanner {
  auth = inject(Auth);

  branchId = input<number | null>(null); // null means all branches

  // Goals are per branch, so undefined (no request) for all branches
  plan = httpResource<TargetPlanReply>(() =>
    this.branchId() === null ? undefined : branchRequest(API_ENDPOINTS.targetPlan, this.branchId()),
  );

  // Backend names in plain words
  leverNames = {
    renewals: 'Save renewals at risk',
    new_members: 'Sign up new members',
    pt: 'Sell personal training',
    upgrades: 'Upgrade to a longer plan',
  };
}
