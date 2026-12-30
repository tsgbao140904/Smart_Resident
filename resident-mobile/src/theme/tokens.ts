import { StyleSheet } from 'react-native';

/**
 * Smart Residence Design System v2.0 — Mobile Tokens
 * Aligned with docs/DESIGN_SYSTEM.md (WCAG 2.2 AA contrast >= 4.5:1, >= 48px touch targets).
 */
export const COLORS = {
  bg: '#F8FAFC',
  surface: '#FFFFFF',
  surfaceSubtle: '#F1F5F9',
  border: '#E2E8F0',
  borderStrong: '#CBD5E1',
  text: '#0F172A',
  textSecondary: '#334155',
  muted: '#475569',
  primary: '#0F4C81',
  primaryDark: '#0B3B66',
  primarySoft: '#EBF4FF',
  accent: '#0D9488',
  accentSoft: '#CCFBF1',
  success: '#15803D',
  successSoft: '#DCFCE7',
  warning: '#B45309',
  warningSoft: '#FEF3C7',
  danger: '#B91C1C',
  dangerSoft: '#FEE2E2',
};

export const SPACING = {
  xs: 4,
  sm: 8,
  md: 12,
  lg: 16,
  xl: 24,
};

export const RADIUS = {
  sm: 8,
  md: 12,
  lg: 16,
  full: 999,
};

export const STATUS_VI: Record<string, string> = {
  received: 'Đã tiếp nhận',
  pending_classification: 'Đang phân loại',
  classified: 'Đã phân loại',
  pending_manager_review: 'Ban quản lý đang xem xét',
  assigned: 'Đã chuyển bộ phận phụ trách',
  in_progress: 'Đang xử lý',
  waiting_for_info: 'Vui lòng bổ sung thông tin',
  resolved: 'Đã xử lý hoàn tất',
  closed: 'Đã đóng',
  reopen_requested: 'Đang yêu cầu kiểm tra lại',
  submitted: 'Đã tiếp nhận',
  approved: 'Đã duyệt',
  completed: 'Hoàn thành',
  rejected: 'Từ chối',
};

export function statusTone(status: string): { bg: string; fg: string } {
  if (['resolved', 'closed', 'completed', 'approved'].includes(status)) {
    return { bg: COLORS.successSoft, fg: COLORS.success };
  }
  if (['pending_manager_review', 'waiting_for_info', 'reopen_requested'].includes(status)) {
    return { bg: COLORS.warningSoft, fg: COLORS.warning };
  }
  if (['rejected'].includes(status)) {
    return { bg: COLORS.dangerSoft, fg: COLORS.danger };
  }
  return { bg: COLORS.primarySoft, fg: COLORS.primary };
}

export const ui = StyleSheet.create({
  screen: { flex: 1, backgroundColor: COLORS.bg },
  content: {
    padding: SPACING.lg,
    paddingBottom: 36,
    width: '100%',
    maxWidth: 640,
    alignSelf: 'center',
  },
  card: {
    backgroundColor: COLORS.surface,
    borderRadius: RADIUS.lg,
    padding: SPACING.lg,
    marginBottom: SPACING.md,
    borderWidth: 1,
    borderColor: COLORS.border,
    shadowColor: '#0F172A',
    shadowOffset: { width: 0, height: 1 },
    shadowOpacity: 0.04,
    shadowRadius: 4,
    elevation: 1,
  },
  title: { fontSize: 20, fontWeight: '700', color: COLORS.text, marginBottom: 4, letterSpacing: -0.2 },
  subtitle: { fontSize: 13.5, color: COLORS.muted, marginBottom: 12, lineHeight: 20 },
  sectionTitle: { fontSize: 16, fontWeight: '700', color: COLORS.text, marginBottom: 10 },
  label: { fontSize: 13, fontWeight: '600', color: COLORS.textSecondary, marginBottom: 6, marginTop: 10 },
  input: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.borderStrong,
    borderRadius: RADIUS.md,
    paddingHorizontal: 14,
    paddingVertical: 12,
    minHeight: 48,
    fontSize: 15,
    color: COLORS.text,
  },
  btnPrimary: {
    backgroundColor: COLORS.primary,
    borderRadius: RADIUS.md,
    minHeight: 48,
    paddingVertical: 13,
    paddingHorizontal: 16,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 12,
  },
  btnPrimaryText: { color: '#FFFFFF', fontWeight: '700', fontSize: 15 },
  btnSecondary: {
    backgroundColor: COLORS.surface,
    borderWidth: 1,
    borderColor: COLORS.borderStrong,
    borderRadius: RADIUS.md,
    minHeight: 48,
    paddingVertical: 11,
    paddingHorizontal: 14,
    alignItems: 'center',
    justifyContent: 'center',
    marginTop: 8,
  },
  btnSecondaryText: { color: COLORS.text, fontWeight: '600', fontSize: 14 },
  badge: {
    alignSelf: 'flex-start',
    backgroundColor: COLORS.primarySoft,
    paddingHorizontal: 10,
    paddingVertical: 4,
    borderRadius: RADIUS.full,
  },
  badgeText: { color: COLORS.primary, fontSize: 12, fontWeight: '700' },
  errorBox: {
    backgroundColor: COLORS.dangerSoft,
    borderWidth: 1,
    borderColor: '#FECACA',
    borderRadius: RADIUS.md,
    padding: 12,
    marginBottom: 12,
  },
  errorText: { color: COLORS.danger, fontSize: 13.5, lineHeight: 19 },
  successBox: {
    backgroundColor: COLORS.successSoft,
    borderWidth: 1,
    borderColor: '#BBF7D0',
    borderRadius: RADIUS.md,
    padding: 12,
    marginBottom: 12,
  },
  successText: { color: COLORS.success, fontSize: 13.5, lineHeight: 19 },
});
