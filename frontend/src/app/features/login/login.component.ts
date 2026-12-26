import { HttpErrorResponse } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { email, form, FormField, FormRoot, required, submit } from '@angular/forms/signals';
import { Router } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { Auth } from '../../shared/services/auth.service';

// The demo users made by backend/app/seed.py
const DEMO_PASSWORD = 'demo1234';
const DEMO_EMAILS = {
  admin: 'admin@gympulse.example',
  manager: 'manager.annanagar@gympulse.example',
};

@Component({
  imports: [
    FormField,
    FormRoot,
    MatButtonModule,
    MatCardModule,
    MatFormFieldModule,
    MatInputModule,
  ],
  selector: 'app-login',
  styleUrl: './login.component.scss',
  templateUrl: './login.component.html',
})
export class Login {
  private auth = inject(Auth);
  private router = inject(Router);

  errorMessage = signal('');

  // What the user types. The form below keeps it up to date
  account = signal({ email: '', password: '' });

  // The form: its rules, and what to do when it is sent
  loginForm = form(
    this.account,
    (field) => {
      required(field.email, { message: 'Enter your email' });
      email(field.email, { message: 'This is not a correct email' });
      required(field.password, { message: 'Enter your password' });
    },
    { submission: { action: () => this.login() } },
  );

  // A demo button fills in the form and sends it
  loginAsDemo(role: 'admin' | 'manager') {
    this.account.set({ email: DEMO_EMAILS[role], password: DEMO_PASSWORD });
    submit(this.loginForm);
  }

  private async login() {
    this.errorMessage.set('');
    const { email, password } = this.account();
    try {
      await this.auth.login(email, password);
      await this.router.navigateByUrl('/dashboard');
    } catch (error) {
      // 401 means the backend answered: wrong email or password
      const wrongLogin = error instanceof HttpErrorResponse && error.status === 401;
      this.errorMessage.set(
        wrongLogin ? 'Wrong email or password' : 'Cannot reach the GymPulse server. Is it running?',
      );
    }
  }
}
