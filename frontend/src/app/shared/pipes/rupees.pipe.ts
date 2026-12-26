import { formatCurrency } from '@angular/common';
import { Pipe, PipeTransform } from '@angular/core';

// 1602216 becomes ₹16,02,216; for TypeScript code, such as charts
export function formatRupees(amount: number): string {
  return formatCurrency(amount, 'en-IN', '₹', 'INR', '1.0-0');
}

// 1500000 becomes ₹15L (15 lakh), for small spaces
export function formatShortRupees(amount: number): string {
  return shortFormat.format(amount);
}

const shortFormat = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  notation: 'compact',
});

// For templates: {{ amount | rupees }}
@Pipe({ name: 'rupees' })
export class RupeesPipe implements PipeTransform {
  // Some amounts come as text, such as "245500.00"
  transform(amount: number | string): string {
    return formatRupees(Number(amount));
  }
}
