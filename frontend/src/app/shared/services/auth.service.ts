import { HttpClient } from '@angular/common/http';
import { inject, Service, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../constants/api_endpoints.constant';
import { LoggedInUser } from '../interfaces/auth.interface';

const STORAGE_KEY = 'gympulse-user';

// Google's special address: clears the sign-in for this site only
const LIVE_SITE_LOGOUT = '/?gcp-iap-mode=CLEAR_LOGIN_COOKIE';

// Handles login, logout and the current user
@Service()
export class Auth {
  private http = inject(HttpClient);

  // Logged-in user, or null
  user = signal<LoggedInUser | null>(this.readSavedUser());

  // True on the live site, where Google asks who you are
  usesGoogle = signal(false);

  // Runs once, before the first page opens
  async checkGoogleSignIn() {
    if (this.user()) return; // already logged in with a password
    try {
      const httpRequest = this.http.get<LoggedInUser>(API_ENDPOINTS.me);
      const { role, branch_id } = await firstValueFrom(httpRequest);
      this.user.set({ access_token: '', role, branch_id });
      this.usesGoogle.set(true);
    } catch {
      // Not the live site: the login page opens
    }
  }

  // Loads the site again, so Google can ask who you are
  signInAgain() {
    window.location.reload();
  }

  // Leaves the live site; you stay signed in to Gmail
  logoutFromLiveSite() {
    window.location.href = LIVE_SITE_LOGOUT;
  }

  async login(email: string, password: string) {
    const httpRequest = this.http.post<LoggedInUser>(API_ENDPOINTS.login, { email, password });
    const user = await firstValueFrom(httpRequest); // a wrong password throws an error
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(user));
    this.user.set(user);
  }

  logout() {
    sessionStorage.removeItem(STORAGE_KEY);
    this.user.set(null);
  }

  // sessionStorage survives a refresh, but not closing the tab
  private readSavedUser(): LoggedInUser | null {
    const saved = sessionStorage.getItem(STORAGE_KEY);
    return saved ? JSON.parse(saved) : null;
  }
}
