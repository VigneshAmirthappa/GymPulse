import { Component } from '@angular/core';
import { BranchList } from './branch/branch_list/branch_list.component';

// Only the admin can open this page
@Component({
  imports: [BranchList],
  selector: 'app-settings',
  styleUrl: './settings.component.scss',
  templateUrl: './settings.component.html',
})
export class Settings {}
