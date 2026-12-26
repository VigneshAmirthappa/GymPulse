import { HttpClient } from '@angular/common/http';
import { inject, Service, signal } from '@angular/core';
import { firstValueFrom } from 'rxjs';

// What the backend sends back after a correct login
export interface LoggedInUser {
  access_token: string; // proves who you are, sent with every later request
  role: 'admin' | 'manager';
  branch_id: number | null; // null for the admin, who sees all branches
}

const STORAGE_KEY = 'gympulse-user';

// Logs in, logs out, and remembers who is logged in
@Service()
export class Auth {
  private http = inject(HttpClient);

  // The logged-in user, or null. Any screen can read it with auth.user()
  user = signal<LoggedInUser | null>(this.readSavedUser());

  async login(email: string, password: string) {
    const request = this.http.post<LoggedInUser>('/api/auth/login', { email, password });
    const user = await firstValueFrom(request); // wait for the answer; a wrong password throws an error
    sessionStorage.setItem(STORAGE_KEY, JSON.stringify(user));
    this.user.set(user);
  }

  logout() {
    sessionStorage.removeItem(STORAGE_KEY);
    this.user.set(null);
  }

  // The browser keeps sessionStorage when you refresh the page, and clears it when you close the tab
  private readSavedUser(): LoggedInUser | null {
    const saved = sessionStorage.getItem(STORAGE_KEY);
    return saved ? JSON.parse(saved) : null;
  }
}
