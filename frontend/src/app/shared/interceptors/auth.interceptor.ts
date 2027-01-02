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

  // Google needs no token; this header makes it answer 401 when the sign-in has expired
  const headers: Record<string, string> = auth.usesGoogle()
    ? { 'X-Requested-With': 'XMLHttpRequest' }
    : { Authorization: `Bearer ${user.access_token}` };

  // Requests cannot be changed, so send a copy with the header
  const requestWithHeader = request.clone({ setHeaders: headers });

  return next(requestWithHeader).pipe(
    catchError((error: HttpErrorResponse) => {
      // 401: the login is no longer valid
      if (error.status === 401 && auth.usesGoogle()) {
        auth.signInAgain();
      } else if (error.status === 401) {
        auth.logout();
        router.navigateByUrl('/login');
      }
      return throwError(() => error); // pass the error on to the page
    }),
  );
};
