import i18n from 'i18next';
import { initReactI18next } from 'react-i18next';
import common from './locales/es/common.json';
import auth from './locales/es/auth.json';
import settings from './locales/es/settings.json';
import masters from './locales/es/masters.json';
import docs from './locales/es/docs.json';
import sales from './locales/es/sales.json';

export const resources = { es: { common, auth, settings, masters, docs, sales } } as const;

void i18n.use(initReactI18next).init({
  resources,
  lng: 'es',
  fallbackLng: 'es',
  defaultNS: 'common',
  ns: ['common', 'auth', 'settings', 'masters', 'docs', 'sales'],
  interpolation: { escapeValue: false },
  returnNull: false,
});

export default i18n;
