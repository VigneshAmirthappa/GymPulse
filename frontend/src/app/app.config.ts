import { registerLocaleData } from '@angular/common';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import indiaFormat from '@angular/common/locales/en-IN';
import {
  ApplicationConfig,
  inject,
  LOCALE_ID,
  provideAppInitializer,
  provideBrowserGlobalErrorListeners,
} from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideEchartsCore } from 'ngx-echarts';
import { routes } from './app.routes';
import { authInterceptor } from './shared/interceptors/auth.interceptor';
import { Auth } from './shared/services/auth.service';

// Show numbers and money the Indian way: ₹15,30,000
registerLocaleData(indiaFormat);

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes),
    provideHttpClient(withInterceptors([authInterceptor])),
    // Wait for this before the first page opens
    provideAppInitializer(() => inject(Auth).checkGoogleSignIn()),
    // Download the chart library only when a chart is shown
    provideEchartsCore({ echarts: () => import('./shared/helpers/echarts.helper') }),
    { provide: LOCALE_ID, useValue: 'en-IN' },
  ],
};
