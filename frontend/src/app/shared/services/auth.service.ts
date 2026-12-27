import { HttpClient } from '@angular/common/http';
import { inject, Service, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../constants/api_endpoints.constant';
import { LoggedInUser } from '../interfaces/logged_in_user.interface';

const STORAGE_KEY = 'gympulse-user';

// Handles login, logout and the current user
@Service()
export class Auth {
  private http = inject(HttpClient);

  // Logged-in user, or null
  user = signal<LoggedInUser | null>(this.readSavedUser());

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
