import {
  createTheme, rem, Button, ActionIcon, Input, InputWrapper, Modal, Tooltip, Paper, Badge,
  Table, Tabs, Notification, Menu, Select, NumberInput, Textarea, Checkbox, Loader, Skeleton,
  type MantineColorsTuple, type CSSVariablesResolver,
} from '@mantine/core';

const brand: MantineColorsTuple = ['#EAF2FF','#D3E3FD','#A9C7FA','#7CABF7','#4F8FF0','#2F76E0','#1D5FC4','#174CA0','#123B7E','#0C2A5C'];
const gray: MantineColorsTuple  = ['#F4F6F9','#EAEDF2','#DDE1E8','#C6CBD6','#A3AAB8','#7A8294','#5B6376','#444B5C','#2E3442','#1B1F29'];
const dark: MantineColorsTuple  = ['#E6E9F0','#B4BAC7','#98A0B0','#6A7287','#454C5E','#343A4A','#2B303E','#222733','#1A1E28','#12151C'];
const red: MantineColorsTuple    = ['#FEF0F0','#FADCDC','#F5B5B5','#EE8A8A','#E55F5F','#D64343','#C42B2B','#A82121','#8A1A1A','#6B1313'];
const green: MantineColorsTuple  = ['#EAF8F0','#D6F2E1','#ACE3C2','#7EDBA3','#4FC47F','#2A9D58','#177A3C','#0F6130','#0B4B26','#073519'];
const yellow: MantineColorsTuple = ['#FFF7E1','#FDEBC8','#FAD78C','#F5C760','#F2B01E','#D9970A','#B87A00','#8A5A00','#6B4600','#4A3000'];
const cyan: MantineColorsTuple   = ['#E6F7FC','#D9F0F7','#B3E1EF','#8FD6EC','#52BDDC','#2399BC','#0E7C9E','#0E5A74','#0A4458','#062E3C'];
const teal: MantineColorsTuple   = ['#E4F6F4','#D4F1EE','#A8E2DC','#7FDAD3','#4CC2BA','#23A39B','#0F847E','#0B5D5B','#084644','#052F2E'];
const violet: MantineColorsTuple = ['#F2EEFD','#E7E0FA','#CFC2F5','#B7A1EF','#9B7DE6','#7C58D6','#5F3FB5','#4A2E94','#38226F','#27184D'];
const orange: MantineColorsTuple = ['#FDF3EA','#F5E4D3','#EDC8A5','#E5A976','#DC8A4A','#C96F2A','#A9571C','#8A4513','#6B3A14','#4A2A10'];

export const theme = createTheme({
  primaryColor: 'brand',
  primaryShade: { light: 6, dark: 3 },
  colors: { brand, gray, dark, red, green, yellow, cyan, teal, violet, orange },
  white: '#FFFFFF',
  black: '#1B1F29',
  autoContrast: true,          // texto oscuro sobre fondos claros (botón primario en oscuro, ámbar)
  luminanceThreshold: 0.35,    // brand.3 (L=0,40) pasa a texto oscuro; brand.6 (L=0,12) se queda en blanco

  fontFamily: '"Inter Variable", Inter, system-ui, -apple-system, "Segoe UI", Roboto, Arial, sans-serif',
  fontFamilyMonospace: 'ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
  fontSizes: { xs: rem(12), sm: rem(13), md: rem(14), lg: rem(16), xl: rem(18) },
  lineHeights: { xs: '1.3', sm: '1.4', md: '1.45', lg: '1.5', xl: '1.5' },
  headings: {
    fontFamily: '"Inter Variable", Inter, system-ui, sans-serif',
    fontWeight: '600',
    sizes: {
      h1: { fontSize: 'var(--erp-fs-2xl)', lineHeight: '1.25' },
      h2: { fontSize: 'var(--erp-fs-xl)',  lineHeight: '1.25' },
      h3: { fontSize: rem(16), lineHeight: '1.3' },
      h4: { fontSize: rem(14), lineHeight: '1.3' },
      h5: { fontSize: rem(13), lineHeight: '1.3' },
      h6: { fontSize: rem(12), lineHeight: '1.3' },
    },
  },

  spacing: { xs: rem(4), sm: rem(8), md: rem(12), lg: rem(16), xl: rem(24) },
  radius:  { xs: rem(2), sm: rem(4), md: rem(6), lg: rem(8), xl: rem(12) },
  defaultRadius: 'md',
  shadows: {
    xs: 'var(--erp-sh-xs)', sm: 'var(--erp-sh-sm)', md: 'var(--erp-sh-md)',
    lg: 'var(--erp-sh-lg)', xl: 'var(--erp-sh-lg)',
  },
  breakpoints: { xs: '30em', sm: '48em', md: '64em', lg: '80em', xl: '96em' },

  focusRing: 'auto',            // el anillo aparece con teclado; el estilo lo fija tokens.css (:focus-visible)
  respectReducedMotion: true,
  cursorType: 'pointer',
  scale: 1,

  components: {
    Button: Button.extend({
      defaultProps: { size: 'sm', fw: 500 },
      styles: { root: { minHeight: 'var(--erp-control-h)' } },
    }),
    ActionIcon: ActionIcon.extend({
      defaultProps: { variant: 'subtle', color: 'gray' },
      styles: { root: { minWidth: 'var(--erp-target-min)', minHeight: 'var(--erp-target-min)' } },
    }),
    Input: Input.extend({ defaultProps: { size: 'sm' } }),
    InputWrapper: InputWrapper.extend({
      defaultProps: { size: 'sm' },
      styles: { label: { fontWeight: 500, fontSize: 'var(--erp-fs-sm)', marginBottom: 4 } },
    }),
    Select: Select.extend({ defaultProps: { size: 'sm', checkIconPosition: 'right', allowDeselect: false } }),
    NumberInput: NumberInput.extend({
      defaultProps: { size: 'sm', hideControls: true, thousandSeparator: false },   // formato lo pone MoneyInput
      styles: { input: { fontVariantNumeric: 'tabular-nums', textAlign: 'right' } },
    }),
    Textarea: Textarea.extend({ defaultProps: { size: 'sm', autosize: true, minRows: 2 } }),
    Checkbox: Checkbox.extend({ defaultProps: { size: 'sm' } }),
    Paper: Paper.extend({ defaultProps: { radius: 'lg', withBorder: true, shadow: 'xs' } }),
    Modal: Modal.extend({
      defaultProps: { radius: 'xl', shadow: 'lg', centered: true, trapFocus: true, returnFocus: true,
                      overlayProps: { backgroundOpacity: 0.5, blur: 0 } },
    }),
    Tooltip: Tooltip.extend({ defaultProps: { withArrow: true, openDelay: 300, events: { hover: true, focus: true, touch: true } } }),
    Badge: Badge.extend({ defaultProps: { radius: 'xs', size: 'sm', variant: 'light', tt: 'none' }, styles: { root: { fontWeight: 500 } } }),
    Table: Table.extend({ defaultProps: { horizontalSpacing: 'sm', verticalSpacing: 0, highlightOnHover: true, withRowBorders: true } }),
    Tabs: Tabs.extend({ defaultProps: { keepMounted: false } }),
    Menu: Menu.extend({ defaultProps: { shadow: 'md', withArrow: false, trapFocus: true, menuItemTabIndex: 0 } }),
    Notification: Notification.extend({ defaultProps: { radius: 'md', withBorder: true } }),
    Loader: Loader.extend({ defaultProps: { type: 'oval', size: 'sm' } }),
    Skeleton: Skeleton.extend({ defaultProps: { animate: true } }),   // se detiene con prefers-reduced-motion
  },

  other: {           // acceso desde componentes propios: theme.other.xxx
    contentMaxWidth: 1440,
    navWidth: 232,
    navWidthCollapsed: 60,
    headerHeight: 52,
    minEditWidthPx: 1024,
    pageSizes: [25, 50, 100],      // máx. 100 (RNF-REN-004)
    defaultPageSize: 25,
  },
});

// Enlaza los tokens --erp-* con las variables internas de Mantine (claro y oscuro).
export const cssVariablesResolver: CSSVariablesResolver = () => ({
  variables: {
    '--input-height-sm': 'var(--erp-control-h)',
    '--button-height-sm': 'var(--erp-control-h)',
  },
  light: {
    '--mantine-color-body': 'var(--erp-bg-app)',
    '--mantine-color-text': 'var(--erp-text)',
    '--mantine-color-dimmed': 'var(--erp-text-dim)',
    '--mantine-color-placeholder': 'var(--erp-text-placeholder)',
    '--mantine-color-anchor': 'var(--erp-link)',
    '--mantine-color-error': 'var(--erp-danger)',
    '--mantine-color-default': 'var(--erp-bg-surface)',
    '--mantine-color-default-hover': 'var(--erp-bg-hover)',
    '--mantine-color-default-color': 'var(--erp-text)',
    '--mantine-color-default-border': 'var(--erp-border-input)',
  },
  dark: {
    '--mantine-color-body': 'var(--erp-bg-app)',
    '--mantine-color-text': 'var(--erp-text)',
    '--mantine-color-dimmed': 'var(--erp-text-dim)',
    '--mantine-color-placeholder': 'var(--erp-text-placeholder)',
    '--mantine-color-anchor': 'var(--erp-link)',
    '--mantine-color-error': 'var(--erp-danger)',
    '--mantine-color-default': 'var(--erp-bg-surface)',
    '--mantine-color-default-hover': 'var(--erp-bg-hover)',
    '--mantine-color-default-color': 'var(--erp-text)',
    '--mantine-color-default-border': 'var(--erp-border-input)',
    '--mantine-color-brand-filled-hover': 'var(--mantine-color-brand-2)',
  },
});
