import { Component } from '@angular/core';
import { KeyNumbers } from './key_numbers/key_numbers.component';

@Component({
  imports: [KeyNumbers],
  selector: 'app-dashboard',
  styleUrl: './dashboard.component.scss',
  templateUrl: './dashboard.component.html',
})
export class Dashboard {}
