import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';
import { API_BASE } from '../constants/api_endpoints.constant';
import { Auth } from '../services/auth.service';

// Adds the login token to every backend request
export const authInterceptor: HttpInterceptorFn = (request, next) => {
  const auth = inject(Auth);
  const router = inject(Router);
  const user = auth.user();

  // Not logged in or not our backend: send unchanged
  if (!user || !request.url.startsWith(API_BASE)) {
    return next(request);
  }

  // Requests cannot be changed, so send a copy with the token
  const requestWithToken = request.clone({
    setHeaders: { Authorization: `Bearer ${user.access_token}` },
  });

  return next(requestWithToken).pipe(
    catchError((error: HttpErrorResponse) => {
      // 401: the token is no longer valid
      if (error.status === 401) {
        auth.logout();
        router.navigateByUrl('/login');
      }
      return throwError(() => error); // pass the error on to the page
    }),
  );
};
