import { DatePipe } from '@angular/common';
import { httpResource } from '@angular/common/http';
import { Component, computed, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { NgxEchartsDirective } from 'ngx-echarts';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { branchRequest } from '../../../shared/helpers/branch_request.helper';
import { RevenueForecastReply } from '../../../shared/interfaces/revenue_forecast_reply.interface';
import { RupeesPipe } from '../../../shared/pipes/rupees.pipe';
import { forecastChart } from '../../../shared/helpers/forecast_chart.helper';

// Chart of expected revenue up to the end of next quarter
@Component({
  imports: [
    DatePipe,
    MatButtonModule,
    MatCardModule,
    MatProgressBarModule,
    NgxEchartsDirective,
    RupeesPipe,
  ],
  selector: 'app-revenue-forecast',
  styleUrl: './revenue_forecast.component.scss',
  templateUrl: './revenue_forecast.component.html',
})
export class RevenueForecast {
  branchId = input<number | null>(null); // null means all branches

  forecast = httpResource<RevenueForecastReply>(() => {
    const httpRequest = branchRequest(API_ENDPOINTS.revenueForecast, this.branchId());
    return httpRequest;
  });

  // Updates when the forecast changes
  chart = computed(() =>
    forecastChart(this.forecast.hasValue() ? this.forecast.value().months : []),
  );
}
