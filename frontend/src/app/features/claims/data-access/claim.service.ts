import {
  HttpClient,
  HttpEvent,
  HttpHeaders
} from '@angular/common/http';

import {
  Injectable,
  inject
} from '@angular/core';

import {
  Observable
} from 'rxjs';


export interface Claim {
  id: string;
  employee_id: number;
  department: string;
  status: string;
  total_amount: number;
}


export interface ExpensePayload {
  category: string;
  description: string;
  amount: string;
  receipt_hash: string | null;
}


@Injectable({
  providedIn: 'root'
})
export class ClaimService {

  private readonly http = inject(HttpClient);


  list(): Observable<Claim[]> {
    return this.http.get<Claim[]>('/claims');
  }


  create(
    expenses: ExpensePayload[]
  ): Observable<Claim> {

    return this.http.post<Claim>(
      '/claims',
      {
        expenses
      }
    );
  }


  uploadReceipt(
    claimId: string,
    file: File
  ): Observable<HttpEvent<unknown>> {

    const body = new FormData();

    body.append('file', file);

    return this.http.post(
      `/claims/${claimId}/receipt`,
      body,
      {
        observe: 'events',
        reportProgress: true
      }
    );
  }


  action(
    claimId: string,
    action: string,
    idempotencyKey?: string
  ): Observable<Claim> {

    let headers = new HttpHeaders();

    if (idempotencyKey) {
      headers = headers.set(
        'Idempotency-Key',
        idempotencyKey
      );
    }

    return this.http.post<Claim>(
      `/claims/${claimId}/${action}`,
      {},
      {
        headers
      }
    );
  }

}