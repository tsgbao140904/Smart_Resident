import React, { useState } from 'react';
import { Link, NavLink, Outlet, useLocation } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  BarChart3,
  Bell,
  Building2,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  FileWarning,
  Headphones,
  LayoutDashboard,
  LogOut,
  Menu,
  ShieldCheck,
  Sparkles,
  Users,
  Wrench,
  X,
  type LucideIcon,
} from 'lucide-react';
import { useAuth } from '@/features/auth/AuthContext';
import { api } from '@/services/apiClient';

interface NavGroup {
  title: string;
  items: Array<{ to: string; label: string; icon: LucideIcon; end?: boolean }>;
}

const ROUTE_BREADCRUMBS: Record<string, string> = {
  '/': 'Tổng quan',
  '/employee': 'Công việc của tôi',
  '/ai-review': 'Xem xét phản ánh',
  '/incidents': 'Quản lý phản ánh',
  '/work-orders': 'Quản lý công việc',
  '/buildings': 'Quản lý căn hộ',
  '/residents': 'Quản lý cư dân',
  '/departments': 'Bộ phận xử lý',
  '/notifications': 'Thông báo',
  '/services': 'Dịch vụ cư dân',
  '/analytics': 'Thống kê',
  '/audit-logs': 'Nhật ký hoạt động',
};

export const AppShell: React.FC = () => {
  const { user, logout } = useAuth();
  const location = useLocation();
  const [collapsed, setCollapsed] = useState(false);
  const [mobileOpen, setMobileOpen] = useState(false);
  const isManager = user?.role === 'manager' || user?.role === 'admin';

  const { data: notifData } = useQuery({
    queryKey: ['topbar-notifs'],
    queryFn: async () => (await api.get('/notifications?unread_only=true&page_size=1')).data,
    staleTime: 30_000,
  });

  const unreadCount = Number(notifData?.unread_count || 0);

  const managerGroups: NavGroup[] = [
    {
      title: 'Phản ánh & Công việc',
      items: [
        { to: '/', label: 'Tổng quan', icon: LayoutDashboard, end: true },
        { to: '/ai-review', label: 'Xem xét phản ánh', icon: Sparkles },
        { to: '/incidents', label: 'Quản lý phản ánh', icon: FileWarning },
        { to: '/work-orders', label: 'Quản lý công việc', icon: ClipboardCheck },
      ],
    },
    {
      title: 'Tòa nhà & Cư dân',
      items: [
        { to: '/buildings', label: 'Quản lý căn hộ', icon: Building2 },
        { to: '/residents', label: 'Quản lý cư dân', icon: Users },
        { to: '/services', label: 'Dịch vụ cư dân', icon: Headphones },
        { to: '/notifications', label: 'Thông báo', icon: Bell },
      ],
    },
    {
      title: 'Tổ chức & Thống kê',
      items: [
        { to: '/departments', label: 'Bộ phận xử lý', icon: Wrench },
        { to: '/analytics', label: 'Thống kê', icon: BarChart3 },
        { to: '/audit-logs', label: 'Nhật ký hoạt động', icon: ShieldCheck },
      ],
    },
  ];

  const employeeGroups: NavGroup[] = [
    {
      title: 'Công việc bộ phận',
      items: [
        { to: '/employee', label: 'Công việc của tôi', icon: Activity, end: true },
        { to: '/work-orders', label: 'Công việc của bộ phận', icon: ClipboardCheck },
        { to: '/notifications', label: 'Thông báo', icon: Bell },
      ],
    },
  ];

  const groups = isManager ? managerGroups : employeeGroups;
  const currentTitle =
    ROUTE_BREADCRUMBS[location.pathname] ||
    (location.pathname.startsWith('/incidents/') ? 'Chi tiết Phản ánh' : 'Smart Residence');
  const initials = (user?.full_name || 'SR')
    .replace(/[^A-Za-zÀ-ỹ\s]/g, ' ')
    .split(/\s+/)
    .filter(Boolean)
    .slice(-2)
    .map((w) => w[0]?.toUpperCase())
    .join('');

  return (
    <div className="layout">
      <a href="#main-content" className="skip-link">
        Chuyển đến nội dung chính
      </a>

      {mobileOpen && (
        <div className="drawer-backdrop" onClick={() => setMobileOpen(false)} aria-hidden="true" />
      )}

      <aside
        className={`sidebar${collapsed ? ' collapsed' : ''}${mobileOpen ? ' mobile-open' : ''}`}
        aria-label="Điều hướng chính"
      >
        <div className="sidebar-top">
          <div className="brand-mark">
            <div className="brand-logo" aria-hidden="true">SR</div>
            <div className="brand-text">
              Smart Residence
              <small>{isManager ? 'Cổng Ban Quản Lý' : user?.employee?.department_name || 'Cổng Nhân viên'}</small>
            </div>
          </div>
          <button
            type="button"
            className="sidebar-toggle"
            aria-label={collapsed ? 'Mở rộng thanh điều hướng' : 'Thu gọn thanh điều hướng'}
            onClick={() => setCollapsed((c) => !c)}
          >
            {collapsed ? <ChevronRight size={15} /> : <ChevronLeft size={15} />}
          </button>
          {mobileOpen && (
            <button
              type="button"
              className="sidebar-mobile-close"
              aria-label="Đóng thanh điều hướng"
              onClick={() => setMobileOpen(false)}
            >
              <X size={16} />
            </button>
          )}
        </div>

        <nav aria-label="Menu điều hướng">
          {groups.map((grp) => (
            <div key={grp.title}>
              <div className="nav-section-label">{grp.title}</div>
              {grp.items.map((item) => {
                const Icon = item.icon;
                return (
                  <NavLink
                    key={item.to}
                    to={item.to}
                    end={item.end}
                    title={collapsed ? item.label : undefined}
                    onClick={() => setMobileOpen(false)}
                    className={({ isActive }) => `nav-link${isActive ? ' active' : ''}`}
                  >
                    <Icon size={17} />
                    <span>{item.label}</span>
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>
      </aside>

      <div className="main-wrap">
        <header className="topbar">
          <div className="topbar-left">
            <button
              type="button"
              className="mobile-menu-btn"
              aria-label={mobileOpen ? 'Đóng menu' : 'Mở menu điều hướng'}
              onClick={() => setMobileOpen((o) => !o)}
            >
              {mobileOpen ? <X size={18} /> : <Menu size={18} />}
            </button>
            <div className="breadcrumb" aria-label="Đường dẫn trang">
              <span>Smart Residence</span>
              <span aria-hidden="true">/</span>
              <strong>{currentTitle}</strong>
            </div>
          </div>

          <div className="topbar-right">
            <Link to="/notifications" className="icon-bell-link" aria-label={`Thông báo (${unreadCount} chưa đọc)`}>
              <Bell size={16} aria-hidden="true" />
              {unreadCount > 0 && <span className="bell-count tabular">{unreadCount > 99 ? '99+' : unreadCount}</span>}
            </Link>
            <div className="user-pill">
              <span className="user-avatar" aria-hidden="true">{initials || 'SR'}</span>
              <span className="user-pill-name" style={{ fontWeight: 600 }}>{user?.full_name}</span>
              <span className="badge badge-blue user-pill-role">{user?.role_name || user?.role}</span>
            </div>
            <button className="btn btn-secondary btn-sm" onClick={logout} type="button" aria-label="Đăng xuất">
              <LogOut size={14} aria-hidden="true" /> <span className="logout-label">Đăng xuất</span>
            </button>
          </div>
        </header>

        <main id="main-content" className="page-body" tabIndex={-1}>
          <Outlet />
        </main>
      </div>
    </div>
  );
};
