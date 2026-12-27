import { HttpClient, httpResource } from '@angular/common/http';
import { Component, inject, signal } from '@angular/core';
import { MatButtonModule } from '@angular/material/button';
import { MatCardModule } from '@angular/material/card';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { firstValueFrom } from 'rxjs';
import { API_ENDPOINTS } from '../../../../shared/constants/api_endpoints.constant';
import { errorMessage } from '../../../../shared/helpers/http.helper';
import { PtPackage } from '../../../../shared/interfaces/pt_package.interface';
import { RupeesPipe } from '../../../../shared/pipes/rupees.pipe';
import { PtPackageForm } from '../pt_package_form/pt_package_form.component';

// The PT (personal training) packages, on the Settings page
@Component({
  imports: [MatButtonModule, MatCardModule, MatProgressBarModule, PtPackageForm, RupeesPipe],
  selector: 'app-pt-package-list',
  styleUrl: './pt_package_list.component.scss',
  templateUrl: './pt_package_list.component.html',
})
export class PtPackageList {
  private http = inject(HttpClient);

  // Also the packages that are switched off
  packages = httpResource<PtPackage[]>(() => {
    const httpRequest = { url: API_ENDPOINTS.ptPackages, params: { include_inactive: true } };
    return httpRequest;
  });

  editedId = signal(0); // the package being changed; 0 means none
  switching = signal(false); // true until the backend answers
  error = signal(''); // why the package was not switched

  // Closes the form and shows the new values
  showChanged() {
    this.editedId.set(0);
    this.packages.reload();
  }

  // Switches a package off, or on again
  async switchPackage(ptPackage: PtPackage) {
    this.switching.set(true);
    this.error.set('');
    try {
      const change = { is_active: !ptPackage.is_active };
      const httpRequest = this.http.patch<PtPackage>(API_ENDPOINTS.ptPackage(ptPackage.id), change);
      await firstValueFrom(httpRequest);
      this.packages.reload();
    } catch (error) {
      this.error.set(errorMessage(error, 'Could not switch the package. Please try again.'));
    } finally {
      this.switching.set(false);
    }
  }
}
