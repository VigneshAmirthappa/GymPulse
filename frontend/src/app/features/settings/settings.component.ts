import { Component } from '@angular/core';
import { BranchList } from './branch/branch_list/branch_list.component';
import { MemberUpload } from './member_upload/member_upload.component';
import { PaymentUpload } from './payment_upload/payment_upload.component';
import { PlanList } from './plan/plan_list/plan_list.component';
import { PtPackageList } from './pt_package/pt_package_list/pt_package_list.component';
import { RulesUpload } from './rules_upload/rules_upload.component';

// Only the admin can open this page
@Component({
  imports: [BranchList, MemberUpload, PaymentUpload, PlanList, PtPackageList, RulesUpload],
  selector: 'app-settings',
  styleUrl: './settings.component.scss',
  templateUrl: './settings.component.html',
})
export class Settings {}
