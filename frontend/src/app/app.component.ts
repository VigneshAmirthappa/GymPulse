import { Component, inject } from '@angular/core';
import { Router, RouterLink, RouterLinkActive, RouterOutlet } from '@angular/router';
import { MatButtonModule } from '@angular/material/button';
import { MatIconModule } from '@angular/material/icon';
import { MatListModule } from '@angular/material/list';
import { MatSidenavModule } from '@angular/material/sidenav';
import { MatToolbarModule } from '@angular/material/toolbar';
import { Auth } from './shared/services/auth.service';

@Component({
  selector: 'app-root',
  // Ready-made router and Material parts that app.html uses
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

  // The screens in the side menu. "path" is the address in app.routes.ts, "icon" is a name from Google's Material Symbols
  // "adminOnly" items are hidden from managers
  menuItems = [
    { name: 'Dashboard', path: '/dashboard', icon: 'dashboard' },
    { name: 'Members', path: '/members', icon: 'group' },
    { name: 'AI Assistant', path: '/ai-assistant', icon: 'chat' },
    { name: 'Campaigns', path: '/campaigns', icon: 'campaign' },
    { name: 'Settings', path: '/settings', icon: 'settings', adminOnly: true },
  ];

  logout() {
    this.auth.logout();
    this.router.navigateByUrl('/login');
  }
}
