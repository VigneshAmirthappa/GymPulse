import { Component } from '@angular/core';
import { KeyNumbers } from './key_numbers/key_numbers.component';
import { RevenueForecast } from './revenue_forecast/revenue_forecast.component';

@Component({
  imports: [KeyNumbers, RevenueForecast],
  selector: 'app-dashboard',
  styleUrl: './dashboard.component.scss',
  templateUrl: './dashboard.component.html',
})
export class Dashboard {}
