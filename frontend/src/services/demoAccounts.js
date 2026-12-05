/* Test logins shown on the login page, for trying each role.
 *
 * These are the sample people backend/seed.py creates when DEMO_MODE=true
 * (see backend/app/demo_data.py): keep the two lists in step. This is display
 * only; the accounts themselves live in the database.
 */
export const DEMO_ACCOUNTS = [
  { name: 'Admin User',    email: 'admin@company.com', password: 'admin123',    role: 'admin',    detail: 'HR Manager, HR' },
  { name: 'Carol Singh',   email: 'carol@company.com', password: 'employee123', role: 'manager',  detail: 'Engineering Manager · Alice and Bob report to her' },
  { name: 'Alice Johnson', email: 'alice@company.com', password: 'employee123', role: 'employee', detail: 'Software Engineer, Engineering' },
  { name: 'Bob Martinez',  email: 'bob@company.com',   password: 'employee123', role: 'employee', detail: 'UI/UX Designer, Design' },
]
