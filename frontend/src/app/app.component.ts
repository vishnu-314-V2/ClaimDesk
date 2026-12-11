import { CommonModule } from '@angular/common';
import { Component, OnInit, computed, effect, inject, signal } from '@angular/core';
import { FormArray, FormBuilder, ReactiveFormsModule, Validators } from '@angular/forms';
import { HttpClient, HttpEventType, HttpErrorResponse } from '@angular/common/http';
import { LiveAnnouncer } from '@angular/cdk/a11y';
import { MatButtonModule } from '@angular/material/button';
import { MatProgressBarModule } from '@angular/material/progress-bar';
import { finalize } from 'rxjs';
import { Claim, ClaimService, ExpensePayload } from './features/claims/data-access/claim.service';
import { NotificationService } from './services/notification.service';

@Component({
  selector: 'app-root',
  standalone: true,
  imports: [CommonModule, ReactiveFormsModule, MatButtonModule, MatProgressBarModule],
  templateUrl: './app.component.html',
  styleUrl: './app.component.css'
})
export class AppComponent implements OnInit {
  private readonly fb = inject(FormBuilder);
  private readonly http = inject(HttpClient);
  private readonly claimsApi = inject(ClaimService);
  private readonly announcer = inject(LiveAnnouncer);
  readonly notificationService = inject(NotificationService);

  private readonly claimsState = signal<Claim[]>([]);
  private readonly roleState = signal('');
  readonly claimsCount = computed(() => this.claimsState().length);
  readonly totalAmountState = computed(() => this.claimsState().reduce((sum, claim) => sum + Number(claim.total_amount || 0), 0));
  readonly pendingCountState = computed(() => this.claimsState().filter(claim => ['submitted', 'manager_approved'].includes(claim.status)).length);
  readonly paidCountState = computed(() => this.claimsState().filter(claim => claim.status === 'paid').length);
  readonly roleLabel = computed(() => this.roleState() || 'employee');

  token = localStorage.getItem('claimdesk_token') || '';
  email = '';
  loading = false;
  error = '';
  success = '';
  mode: 'login' | 'register' = 'login';
  showNotifications = false;
  uploadProgress = 0;
  isUploading = false;
  selectedReceipt: File | null = null;

  readonly claimsForm = this.fb.group({
    expenses: this.fb.array([this.createExpenseGroup()])
  });

  readonly loginForm = this.fb.group({
    email: ['', [Validators.required, Validators.email]],
    password: ['', Validators.required]
  });

  readonly registerForm = this.fb.group({
    email: ['', [Validators.required, Validators.email]],
    full_name: ['', [Validators.required, Validators.minLength(2)]],
    password: ['', [Validators.required, Validators.minLength(10)]],
    department: ['', Validators.required]
  });

  readonly categories = [
    { label: 'Travel', value: 'travel' },
    { label: 'Food', value: 'food' },
    { label: 'Accommodation', value: 'accommodation' }
  ];

  constructor() {
    effect(() => {
      const role = this.roleState();
      document.title = role ? `${this.titleForRole(role)} | ClaimDesk` : 'ClaimDesk';
    });
  }

  ngOnInit(): void {
    if (this.token) {
      this.roleState.set(this.readRole(this.token));
      this.notificationService.connect(this.token);
      this.loadClaims();
    }
  }

  get claims(): Claim[] { return this.claimsState(); }
  set claims(value: Claim[]) { this.claimsState.set(value); }
  get role(): string { return this.roleState(); }
  set role(value: string) { this.roleState.set(value); }
  get isLoggedIn(): boolean { return !!this.token; }
  get dashboardTitle(): string { return this.titleForRole(this.role); }
  get totalAmount(): number { return this.totalAmountState(); }
  get pendingCount(): number { return this.pendingCountState(); }
  get paidCount(): number { return this.paidCountState(); }
  get expenses(): FormArray { return this.claimsForm.controls.expenses; }
  get draftTotal(): number {
    return this.expenses.controls.reduce((sum, control) => sum + Number(control.get('amount')?.value || 0), 0);
  }

  private createExpenseGroup() {
    return this.fb.group({
      category: ['travel', Validators.required],
      description: ['', [Validators.required, Validators.maxLength(250)]],
      amount: [null as number | null, [Validators.required, Validators.min(0.01)]]
    });
  }

  addExpense(): void { this.expenses.push(this.createExpenseGroup()); }
  removeExpense(index: number): void {
    if (this.expenses.length > 1) this.expenses.removeAt(index);
  }

  private titleForRole(role: string): string {
    if (role === 'manager') return 'Manager Dashboard';
    if (role === 'finance') return 'Finance Dashboard';
    return 'Employee Dashboard';
  }

  toggleNotifications(): void {
    this.showNotifications = !this.showNotifications;
    if (this.showNotifications) this.notificationService.markAllRead();
  }

  private readRole(token: string): string {
    try {
      const payload = token.split('.')[1].replace(/-/g, '+').replace(/_/g, '/');
      const decoded = JSON.parse(atob(payload.padEnd(Math.ceil(payload.length / 4) * 4, '=')));
      return decoded.role || '';
    } catch { return ''; }
  }

  login(): void {
    this.clearMessages();
    if (this.loginForm.invalid) { this.loginForm.markAllAsTouched(); return; }
    this.loading = true;
    this.http.post<{ access_token: string }>('/auth/login', this.loginForm.getRawValue())
      .pipe(finalize(() => this.loading = false))
      .subscribe({ next: response => { this.setSession(response.access_token); this.loadClaims(); }, error: error => this.handleError(error) });
  }

  register(): void {
    this.clearMessages();
    if (this.registerForm.invalid) { this.registerForm.markAllAsTouched(); return; }
    this.loading = true;
    this.http.post('/auth/register', this.registerForm.getRawValue())
      .pipe(finalize(() => this.loading = false))
      .subscribe({ next: () => {
        this.success = 'Registration successful. Please log in.';
        this.loginForm.patchValue({ email: this.registerForm.controls.email.value });
        this.mode = 'login';
      }, error: error => this.handleError(error) });
  }

  private setSession(token: string): void {
    this.token = token;
    localStorage.setItem('claimdesk_token', token);
    this.role = this.readRole(token);
    this.notificationService.connect(token);
  }

  logout(): void {
    this.notificationService.disconnect();
    this.token = '';
    this.role = '';
    this.email = '';
    this.claims = [];
    this.showNotifications = false;
    localStorage.removeItem('claimdesk_token');
    this.loading = false;
    this.clearMessages();
  }

  loadClaims(): void {
    if (!this.token) return;
    this.loading = true;
    this.claimsApi.list().pipe(finalize(() => this.loading = false)).subscribe({
      next: data => this.claims = data,
      error: error => this.error = this.getErrorMessage(error)
    });
  }

  onFileSelected(event: Event): void {
    const input = event.target as HTMLInputElement;
    this.selectedReceipt = input.files?.[0] || null;
    this.error = '';
    if (this.selectedReceipt && !this.validReceipt(this.selectedReceipt)) {
      this.error = 'Choose a PDF, JPEG or PNG receipt up to 5 MB.';
      this.selectedReceipt = null;
      input.value = '';
    }
  }

  private validReceipt(file: File): boolean {
    return ['image/jpeg', 'image/png', 'application/pdf'].includes(file.type) && file.size <= 5 * 1024 * 1024;
  }

  async createClaim(): Promise<void> {
    this.clearMessages();
    if (this.claimsForm.invalid || !this.selectedReceipt) {
      this.claimsForm.markAllAsTouched();
      this.error = this.selectedReceipt ? 'Please correct the highlighted expense fields.' : 'Please attach a receipt (PDF, JPEG or PNG).';
      return;
    }
    if (this.loading) return;
    this.loading = true;
    try {
      const file = this.selectedReceipt;
      const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
      const receiptHash = Array.from(new Uint8Array(digest)).map(byte => byte.toString(16).padStart(2, '0')).join('');
      const expenses: ExpensePayload[] = this.expenses.getRawValue().map(item => ({
        category: item.category ?? 'travel',
        description: (item.description ?? '').trim(),
        amount: Number(item.amount).toFixed(2),
        // The backend accepts a receipt hash on each expense; this claim has one shared receipt.
        receipt_hash: receiptHash
      }));
      this.claimsApi.create(expenses).pipe(finalize(() => this.loading = false)).subscribe({
        next: claim => this.uploadReceipt(claim.id, file),
        error: error => this.handleError(error)
      });
    } catch {
      this.loading = false;
      this.error = 'Could not process the receipt file.';
    }
  }

  private uploadReceipt(claimId: string, file: File): void {
    this.isUploading = true;
    this.uploadProgress = 0;
    this.claimsApi.uploadReceipt(claimId, file).pipe(finalize(() => {
      this.isUploading = false;
      this.loading = false;
    })).subscribe({
      next: event => {
        if (event.type === HttpEventType.UploadProgress && event.total) {
          this.uploadProgress = Math.round(100 * event.loaded / event.total);
        }
        if (event.type === HttpEventType.Response) {
          this.success = 'Claim created and receipt uploaded successfully.';
          this.resetClaimForm();
          this.announcer.announce(this.success);
          this.loadClaims();
        }
      },
      error: error => {
        this.error = `Claim was created, but receipt upload failed. Claim ID: ${claimId}. ${this.getErrorMessage(error)}`;
        this.loadClaims();
      }
    });
  }

  private resetClaimForm(): void {
    this.claimsForm.setControl('expenses', this.fb.array([this.createExpenseGroup()]));
    this.selectedReceipt = null;
    this.uploadProgress = 0;
  }

  performAction(claim: Claim, action: string): void {
    if (this.loading) return;
    this.clearMessages();
    this.loading = true;
    const key = action === 'pay' ? crypto.randomUUID() : undefined;
    this.claimsApi.action(claim.id, action, key).pipe(finalize(() => this.loading = false)).subscribe({
      next: () => { this.success = `Claim ${action} successful.`; this.loadClaims(); },
      error: error => { this.error = this.getErrorMessage(error); this.loadClaims(); }
    });
  }

  canSubmit(claim: Claim): boolean { return this.role === 'employee' && claim.status === 'draft'; }
  canEditWorkflow(claim: Claim): boolean { return this.role === 'manager' && claim.status === 'submitted'; }
  canFinanceApprove(claim: Claim): boolean { return this.role === 'finance' && claim.status === 'manager_approved' && Number(claim.total_amount) > 25000; }
  canPay(claim: Claim): boolean {
    return this.role === 'finance' && (claim.status === 'finance_approved' || (claim.status === 'manager_approved' && Number(claim.total_amount) <= 25000));
  }
  statusClass(status: string): string { return status.toLowerCase().replace(/_/g, '-'); }

  private handleError(error: HttpErrorResponse): void {
    this.loading = false;
    this.error = this.getErrorMessage(error);
  }

  private getErrorMessage(error: HttpErrorResponse): string {
    if (typeof error.error?.detail === 'string') return error.error.detail;
    return error.message || 'Something went wrong.';
  }

  private clearMessages(): void { this.error = ''; this.success = ''; }
}
