import { useLanguage } from '../context/LanguageContext';
import en from '../locales/en.json';
import ja from '../locales/ja.json';

const translations = {
  en,
  ja,
};

export const useTranslation = () => {
  const { language } = useLanguage();

  const t = (key) => {
    const keys = key.split('.');
    let value = translations[language];

    for (const k of keys) {
      if (value && typeof value === 'object' && k in value) {
        value = value[k];
      } else {
        return key; // Return key if translation not found
      }
    }

    return value;
  };

  return { t, language };
};
