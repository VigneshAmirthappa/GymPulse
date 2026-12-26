import { Routes } from '@angular/router';
import { AiAssistant } from '../features/ai-assistant/ai-assistant';
import { Campaigns } from '../features/campaigns/campaigns';
import { Dashboard } from '../features/dashboard/dashboard';
import { Login } from '../features/login/login';
import { Members } from '../features/members/members';
import { Settings } from '../features/settings/settings';
import { adminGuard } from '../shared/guards/admin-guard';
import { authGuard } from '../shared/guards/auth-guard';

// Each web address and the page it shows. canActivate lists the guards that decide if it may open
export const routes: Routes = [
  // No page in the address: open the dashboard. Its guard sends you to the login page if needed
  { path: '', redirectTo: 'dashboard', pathMatch: 'full' },
  { path: 'login', component: Login },
  { path: 'dashboard', component: Dashboard, canActivate: [authGuard] },
  { path: 'members', component: Members, canActivate: [authGuard] },
  { path: 'ai-assistant', component: AiAssistant, canActivate: [authGuard] },
  { path: 'campaigns', component: Campaigns, canActivate: [authGuard] },
  { path: 'settings', component: Settings, canActivate: [authGuard, adminGuard] },
  // wild card route for unknown address: open the dashboard. Must stay last
  { path: '**', redirectTo: 'dashboard' },
];
