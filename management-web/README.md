# Smart Residence — Management & Employee Web (React + TypeScript + Vite)

## Kiến trúc Feature-based
```text
management-web/src/
├── app/            # App root, React Query provider, router & RBAC route guards
├── components/
│   ├── layouts/    # AppShell (collapsible sidebar, mobile drawer, breadcrumb, topbar)
│   └── ui/         # Reusable Design System primitives (PageHeader, KpiCard, EmptyState, Skeleton, Pagination)
├── features/       # auth, dashboard, incidents, work-orders, buildings, residents, departments, notifications, services, analytics, audit-logs
├── services/       # Axios API client (/api, token refresh rotation)
├── styles/         # Design System tokens.css & global.css
├── types/          # Shared TypeScript interfaces
├── utils/          # Vietnamese operational labels & status badge helpers
└── tests/          # Vitest + React Testing Library suite
```

## Lệnh phát triển & kiểm thử
```powershell
npm install
npm run typecheck
npm test
npm run build
npm run dev   # http://localhost:5173 (kết nối Backend http://127.0.0.1:8000/api)
```
