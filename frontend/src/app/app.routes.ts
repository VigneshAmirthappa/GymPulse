import { Routes } from '@angular/router';
import { AiAssistant } from './features/ai_assistant/ai_assistant.component';
import { Campaigns } from './features/campaigns/campaigns.component';
import { Dashboard } from './features/dashboard/dashboard.component';
import { Login } from './features/login/login.component';
import { Settings } from './features/settings/settings.component';
import { adminGuard } from './shared/guards/admin.guard';
import { authGuard } from './shared/guards/auth.guard';

// Page for each address; canActivate guards decide who may open it
export const routes: Routes = [
  // Empty address opens the dashboard
  { path: '', redirectTo: 'dashboard', pathMatch: 'full' },
  { path: 'login', component: Login },
  { path: 'dashboard', component: Dashboard, canActivate: [authGuard] },
  // Downloaded only when opened, because the table package is big
  {
    path: 'members',
    loadComponent: () =>
      import('./features/members/members.component').then((file) => file.Members),
    canActivate: [authGuard],
  },
  { path: 'ai-assistant', component: AiAssistant, canActivate: [authGuard] },
  { path: 'campaigns', component: Campaigns, canActivate: [authGuard] },
  { path: 'settings', component: Settings, canActivate: [authGuard, adminGuard] },
  // Wild card route for unknown addresses
  { path: '**', redirectTo: 'dashboard' },
];
