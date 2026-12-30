import React from 'react';
import { Text, TouchableOpacity, View, type StyleProp, type ViewStyle } from 'react-native';
import { COLORS, RADIUS, STATUS_VI, statusTone, ui } from '../../theme/tokens';

export const StatusPill: React.FC<{ status: string }> = ({ status }) => {
  const tone = statusTone(status);
  return (
    <View style={[ui.badge, { backgroundColor: tone.bg }]}>
      <Text style={[ui.badgeText, { color: tone.fg }]}>{STATUS_VI[status] || status}</Text>
    </View>
  );
};

export const AlertBanner: React.FC<{ variant: 'error' | 'success'; message: string }> = ({ variant, message }) => (
  <View style={variant === 'error' ? ui.errorBox : ui.successBox} accessibilityRole="alert">
    <Text style={variant === 'error' ? ui.errorText : ui.successText}>{message}</Text>
  </View>
);

export const SectionHeader: React.FC<{
  title: string;
  actionLabel?: string;
  onAction?: () => void;
}> = ({ title, actionLabel, onAction }) => (
  <View style={{ flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginBottom: 10 }}>
    <Text style={[ui.sectionTitle, { marginBottom: 0 }]}>{title}</Text>
    {actionLabel && onAction && (
      <TouchableOpacity onPress={onAction} hitSlop={8}>
        <Text style={{ color: COLORS.primary, fontSize: 13, fontWeight: '700' }}>{actionLabel}</Text>
      </TouchableOpacity>
    )}
  </View>
);

export const EmptyCard: React.FC<{ title: string; subtitle?: string; style?: StyleProp<ViewStyle> }> = ({
  title,
  subtitle,
  style,
}) => (
  <View style={[ui.card, { alignItems: 'center', paddingVertical: 24 }, style]}>
    <Text style={{ fontWeight: '700', color: COLORS.text, fontSize: 15, textAlign: 'center' }}>{title}</Text>
    {subtitle && (
      <Text style={{ color: COLORS.muted, fontSize: 13, marginTop: 4, textAlign: 'center', lineHeight: 19 }}>
        {subtitle}
      </Text>
    )}
  </View>
);

export const BrandEmblem: React.FC<{ size?: number }> = ({ size = 48 }) => (
  <View
    style={{
      width: size,
      height: size,
      borderRadius: RADIUS.md,
      backgroundColor: COLORS.primary,
      alignItems: 'center',
      justifyContent: 'center',
    }}
  >
    <Text style={{ color: '#FFFFFF', fontWeight: '800', fontSize: Math.round(size * 0.4) }}>SR</Text>
  </View>
);
