import { inject } from '@angular/core';
import { CanActivateFn, Router } from '@angular/router';
import { Auth } from '../services/auth.service';

// Opens the page only for the admin. Sends a manager to the dashboard
export const adminGuard: CanActivateFn = () => {
  const auth = inject(Auth);
  const router = inject(Router);
  return auth.user()?.role === 'admin' ? true : router.parseUrl('/dashboard');
};
