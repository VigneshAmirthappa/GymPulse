import { BreakpointObserver } from '@angular/cdk/layout';
import { Component, inject, signal } from '@angular/core';
import { toSignal } from '@angular/core/rxjs-interop';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { map } from 'rxjs';
import { Auth } from './shared/services/auth.service';

@Component({
  selector: 'app-root',
  // Parts used in the template
  imports: [
    RouterLink,
    RouterLinkActive,
    RouterOutlet,
    MatButtonModule,
    MatIconModule,
    MatListModule,
    MatSidenavModule,
    MatToolbarModule,
  ],
  templateUrl: './app.component.html',
  styleUrl: './app.component.scss',
})
export class App {
  auth = inject(Auth);
  private router = inject(Router);

  title = 'GymPulse';

  // True on a small screen; changes when the window is resized
  isPhone = toSignal(
    inject(BreakpointObserver)
      .observe('(max-width: 768px)')
      .pipe(map((screen) => screen.matches)),
    { initialValue: false },
  );

  // Phone only: the menu opens with the ☰ button
  menuOpen = signal(false);

  // Side menu items; managers do not see the adminOnly ones
  menuItems = [
    { name: 'Dashboard', path: '/dashboard', icon: 'dashboard' },
    { name: 'Members', path: '/members', icon: 'group' },
    { name: 'AI Assistant', path: '/ai-assistant', icon: 'chat' },
    { name: 'Campaigns', path: '/campaigns', icon: 'campaign' },
    { name: 'Settings', path: '/settings', icon: 'settings', adminOnly: true },
  ];

  logout() {
    if (this.auth.usesGoogle()) {
      this.auth.logoutFromLiveSite();
      return;
    }
    this.auth.logout();
    this.router.navigateByUrl('/login');
  }
}
