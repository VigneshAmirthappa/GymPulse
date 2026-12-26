import { HttpErrorResponse, HttpInterceptorFn } from '@angular/common/http';
import { inject } from '@angular/core';
import { Router } from '@angular/router';
import { catchError, throwError } from 'rxjs';
import { API_BASE } from '../constants/api_endpoints.constant';
import { Auth } from '../services/auth.service';

// Runs for every request: adds the login token before it goes to the backend
export const authInterceptor: HttpInterceptorFn = (request, next) => {
  const auth = inject(Auth);
  const router = inject(Router);
  const user = auth.user();

  // Not logged in, or not our backend: send the request as it is
  if (!user || !request.url.startsWith(API_BASE)) {
    return next(request);
  }

  // A request cannot be changed, so we send a copy that has the token
  const requestWithToken = request.clone({
    setHeaders: { Authorization: `Bearer ${user.access_token}` },
  });

  return next(requestWithToken).pipe(
    catchError((error: HttpErrorResponse) => {
      // 401: the backend no longer accepts the token, for example because it expired
      if (error.status === 401) {
        auth.logout();
        router.navigateByUrl('/login');
      }
      return throwError(() => error); // the page that asked still gets the error
    }),
  );
};
