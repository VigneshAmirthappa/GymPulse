// Reply after a correct login
export interface LoggedInUser {
  access_token: string; // sent with every later request
  role: 'admin' | 'manager';
  branch_id: number | null; // null for the admin
}
