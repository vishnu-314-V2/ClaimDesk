import { describe, it, expect, beforeEach } from 'vitest';
import { render, screen } from '@testing-library/angular';
import { provideHttpClient } from '@angular/common/http';
import { AppComponent } from './app.component';

describe('ClaimDesk AppComponent', () => {
  beforeEach(() => localStorage.clear());

  const renderApp = () => render(AppComponent, { providers: [provideHttpClient()] });

  it('renders the login screen', async () => {
    await renderApp();
    expect(screen.getByRole('button', { name: /login/i })).toBeTruthy();
  });

  it('starts in login mode', async () => {
    const { fixture } = await renderApp();
    expect(fixture.componentInstance.mode).toBe('login');
    expect(fixture.componentInstance.isLoggedIn).toBe(false);
  });

  it('calculates total claim amount through computed state', async () => {
    const { fixture } = await renderApp();
    fixture.componentInstance.claims = [
      { id: '1', employee_id: 1, department: 'testing', status: 'paid', total_amount: 15000 },
      { id: '2', employee_id: 2, department: 'testing', status: 'submitted', total_amount: 31400 }
    ];
    expect(fixture.componentInstance.totalAmount).toBe(46400);
    expect(fixture.componentInstance.totalAmountState()).toBe(46400);
  });

  it('calculates pending and paid claim counts', async () => {
    const { fixture } = await renderApp();
    fixture.componentInstance.claims = [
      { id: '1', employee_id: 1, department: 'testing', status: 'submitted', total_amount: 1000 },
      { id: '2', employee_id: 1, department: 'testing', status: 'manager_approved', total_amount: 2000 },
      { id: '3', employee_id: 1, department: 'testing', status: 'paid', total_amount: 3000 }
    ];
    expect(fixture.componentInstance.pendingCount).toBe(2);
    expect(fixture.componentInstance.paidCount).toBe(1);
  });

  it('identifies the manager dashboard', async () => {
    const { fixture } = await renderApp();
    fixture.componentInstance.role = 'manager';
    expect(fixture.componentInstance.dashboardTitle).toBe('Manager Dashboard');
  });

  it('allows finance to pay an approved claim at or below the threshold', async () => {
    const { fixture } = await renderApp();
    const component = fixture.componentInstance;
    component.role = 'finance';
    expect(component.canPay({ id: '1', employee_id: 1, department: 'testing', status: 'manager_approved', total_amount: 15000 })).toBe(true);
  });

  it('prevents employees from paying claims', async () => {
    const { fixture } = await renderApp();
    const component = fixture.componentInstance;
    component.role = 'employee';
    expect(component.canPay({ id: '1', employee_id: 1, department: 'testing', status: 'manager_approved', total_amount: 15000 })).toBe(false);
  });

  it('supports adding and removing expense lines', async () => {
    const { fixture } = await renderApp();
    const component = fixture.componentInstance;
    component.addExpense();
    expect(component.expenses.length).toBe(2);
    component.removeExpense(1);
    expect(component.expenses.length).toBe(1);
    component.removeExpense(0);
    expect(component.expenses.length).toBe(1);
  });

  it('calculates the live draft total', async () => {
    const { fixture } = await renderApp();
    const component = fixture.componentInstance;
    component.expenses.at(0).patchValue({ amount: 1250 });
    component.addExpense();
    component.expenses.at(1).patchValue({ amount: 750 });
    expect(component.draftTotal).toBe(2000);
  });

  it('clears session during logout', async () => {
    const { fixture } = await renderApp();
    const component = fixture.componentInstance;
    component.token = 'test-token';
    component.role = 'manager';
    localStorage.setItem('claimdesk_token', 'test-token');
    component.logout();
    expect(component.token).toBe('');
    expect(component.role).toBe('');
    expect(localStorage.getItem('claimdesk_token')).toBeNull();
  });
});
