// Every backend address starts with this
export const API_BASE = '/api/';

// All the backend addresses the app uses, grouped by page
export const API_ENDPOINTS = {
  // Login page
  login: `${API_BASE}auth/login`,

  // Dashboard page
  keyNumbers: `${API_BASE}dashboard/kpis`, // the 4 cards at the top
  revenueForecast: `${API_BASE}forecast/revenue`, // the forecast chart
};
