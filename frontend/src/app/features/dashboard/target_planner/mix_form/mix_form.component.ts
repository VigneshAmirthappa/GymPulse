import { Component, input, linkedSignal, output } from '@angular/core';
import { form, FormField, FormRoot, max, min, required, validate } from '@angular/forms/signals';
import { MatButtonModule } from '@angular/material/button';
import { MatFormFieldModule } from '@angular/material/form-field';
import { MatInputModule } from '@angular/material/input';
import { LEVER_NAMES } from '../../../../shared/constants/lever_names.constant';
import { Mix, MixDraft } from '../../../../shared/interfaces/dashboard.interface';

// Picks how much of the gap each action should close
@Component({
  imports: [FormField, FormRoot, MatButtonModule, MatFormFieldModule, MatInputModule],
  selector: 'app-mix-form',
  styleUrl: './mix_form.component.scss',
  templateUrl: './mix_form.component.html',
})
export class MixForm {
  mix = input.required<Mix>(); // the mix of the plan on screen
  changed = output<Mix>();

  leverNames = LEVER_NAMES;
  levers = ['renewals', 'new_members', 'pt', 'upgrades'] as const;

  // What the user types; starts from the mix() on screen
  draft = linkedSignal<MixDraft>(() => ({ ...this.mix() }));

  // Form rules and submit action
  mixForm = form(
    this.draft,
    (field) => {
      for (const lever of this.levers) {
        required(field[lever], { message: 'Enter a share' });
        min(field[lever], 0, { message: 'At least 0' });
        max(field[lever], 100, { message: 'At most 100' });
      }
      validate(field, () =>
        // Small tolerance, because decimals do not add up exactly
        Math.abs(this.total() - 100) < 0.01
          ? undefined
          : { kind: 'total', message: 'The shares must add up to 100%' },
      );
    },
    // The rules allow no empty box, so the draft is a full mix here
    { submission: { action: async () => this.changed.emit({ ...this.draft() } as Mix) } },
  );

  // All 4 shares together; an empty box counts as 0
  total() {
    return this.levers.reduce((sum, lever) => sum + (this.draft()[lever] ?? 0), 0);
  }
}
