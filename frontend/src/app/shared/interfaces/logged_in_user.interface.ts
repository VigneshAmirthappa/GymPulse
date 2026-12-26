// What the backend sends back after a correct login
export interface LoggedInUser {
  access_token: string; // proves who you are, sent with every later request
  role: 'admin' | 'manager';
  branch_id: number | null; // null for the admin, who sees all branches
}
