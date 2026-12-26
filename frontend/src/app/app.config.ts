import { registerLocaleData } from '@angular/common';
import { provideHttpClient, withInterceptors } from '@angular/common/http';
import indiaFormat from '@angular/common/locales/en-IN';
import { ApplicationConfig, LOCALE_ID, provideBrowserGlobalErrorListeners } from '@angular/core';
import { provideRouter } from '@angular/router';
import { provideEchartsCore } from 'ngx-echarts';
import { routes } from './app.routes';
import { authInterceptor } from './shared/interceptors/auth.interceptor';

// Show numbers and money the Indian way: ₹15,30,000
registerLocaleData(indiaFormat);

export const appConfig: ApplicationConfig = {
  providers: [
    provideBrowserGlobalErrorListeners(),
    provideRouter(routes),
    provideHttpClient(withInterceptors([authInterceptor])),
    // The chart library is big, so the browser downloads it only when a chart is shown
    provideEchartsCore({ echarts: () => import('./shared/helpers/echarts.helper') }),
    { provide: LOCALE_ID, useValue: 'en-IN' },
  ],
};
