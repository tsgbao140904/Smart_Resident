import React from 'react';

export const PageHeader: React.FC<{
  title: string;
  subtitle?: string;
  actions?: React.ReactNode;
}> = ({ title, subtitle, actions }) => (
  <div className="page-header">
    <div>
      <h1>{title}</h1>
      {subtitle && <p>{subtitle}</p>}
    </div>
    {actions && <div className="page-actions">{actions}</div>}
  </div>
);

export const KpiCard: React.FC<{
  label: string;
  value: React.ReactNode;
  sub?: React.ReactNode;
  accentColor?: string;
  icon?: React.ReactNode;
}> = ({ label, value, sub, accentColor, icon }) => (
  <div className="card kpi-card">
    <div className="kpi-top">
      <span className="kpi-label">{label}</span>
      {icon && <span aria-hidden="true" style={{ color: accentColor || 'var(--sr-text-muted)' }}>{icon}</span>}
    </div>
    <span className="kpi-value" style={accentColor ? { color: accentColor } : undefined}>{value}</span>
    {sub && <span className="kpi-sub">{sub}</span>}
  </div>
);

export const EmptyState: React.FC<{ message: string; action?: React.ReactNode }> = ({ message, action }) => (
  <div className="empty-state">
    <p style={{ margin: 0 }}>{message}</p>
    {action && <div style={{ marginTop: 12 }}>{action}</div>}
  </div>
);

export const ErrorBanner: React.FC<{ message: string }> = ({ message }) => (
  <div className="alert alert-error" role="alert">
    {message}
  </div>
);

export const SuccessBanner: React.FC<{ message: string }> = ({ message }) => (
  <div className="alert alert-success" role="status" aria-live="polite">
    {message}
  </div>
);

export const LoadingSkeleton: React.FC<{ rows?: number }> = ({ rows = 4 }) => (
  <div className="card" aria-busy="true" aria-label="Đang tải dữ liệu">
    {Array.from({ length: rows }).map((_, i) => (
      <div key={i} className="skeleton-block" style={{ marginBottom: i === rows - 1 ? 0 : 12, width: `${95 - i * 8}%` }} />
    ))}
  </div>
);

export const PaginationBar: React.FC<{
  page: number;
  pageSize: number;
  total: number;
  unitLabel?: string;
  onPageChange: (nextPage: number) => void;
}> = ({ page, pageSize, total, unitLabel = 'bản ghi', onPageChange }) => (
  <div className="pagination-bar">
    <span className="tabular">Tổng số: <strong>{total}</strong> {unitLabel}</span>
    <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
      <button type="button" className="btn btn-secondary btn-sm" disabled={page <= 1} onClick={() => onPageChange(page - 1)}>
        Trang trước
      </button>
      <span className="tabular">Trang {page}</span>
      <button type="button" className="btn btn-secondary btn-sm" disabled={page * pageSize >= total} onClick={() => onPageChange(page + 1)}>
        Trang sau
      </button>
    </div>
  </div>
);
