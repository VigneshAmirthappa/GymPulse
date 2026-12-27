import { DecimalPipe } from '@angular/common';
import { httpResource } from '@angular/common/http';
import { Component, input } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
import { branchRequest } from '../../../shared/helpers/branch_request.helper';
import { KeyNumbersReply } from '../../../shared/interfaces/key_numbers_reply.interface';
import { RupeesPipe } from '../../../shared/pipes/rupees.pipe';

// The 4 cards at the top of the dashboard
@Component({
  imports: [
    DecimalPipe,
    MatButtonModule,
    MatCardModule,
    MatIconModule,
    MatProgressBarModule,
    RupeesPipe,
  ],
  selector: 'app-key-numbers',
  styleUrl: './key_numbers.component.scss',
  templateUrl: './key_numbers.component.html',
})
export class KeyNumbers {
  branchId = input<number | null>(null); // null means all branches

  // Loads again when branchId changes
  numbers = httpResource<KeyNumbersReply>(() => {
    const httpRequest = branchRequest(API_ENDPOINTS.keyNumbers, this.branchId());
    return httpRequest;
  });
}
