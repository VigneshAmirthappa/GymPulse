import { DecimalPipe } from '@angular/common';
import { httpResource } from '@angular/common/http';
import { Component } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatIconModule } from '@angular/material/icon';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { API_ENDPOINTS } from '../../../shared/constants/api_endpoints.constant';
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
  // Asks the backend as soon as the page opens. No subscribe() needed
  numbers = httpResource<KeyNumbersReply>(() => API_ENDPOINTS.keyNumbers);
}
