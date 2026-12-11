import { HttpInterceptorFn } from '@angular/common/http';

export const authInterceptor: HttpInterceptorFn = (request, next) => {
  const token = localStorage.getItem('claimdesk_token');
  const isAuthRequest = request.url.includes('/auth/login') || request.url.includes('/auth/register');

  if (!token || isAuthRequest || request.url.startsWith('http')) {
    return next(request);
  }

  return next(request.clone({
    setHeaders: { Authorization: `Bearer ${token}` }
  }));
};
