import React from 'react';
import { useLanguage } from '../context/LanguageContext';
import { useTranslation } from '../hooks/useTranslation';
import './LanguageSwitcher.css';

const LanguageSwitcher = () => {
  const { language, switchLanguage } = useLanguage();
  const { t } = useTranslation();

  return (
    <div className="language-switcher">
      <button
        className={`lang-btn ${language === 'en' ? 'active' : ''}`}
        onClick={() => switchLanguage('en')}
        title={t('common.english')}
      >
        🇬🇧 EN
      </button>
      <button
        className={`lang-btn ${language === 'ja' ? 'active' : ''}`}
        onClick={() => switchLanguage('ja')}
        title={t('common.japanese')}
      >
        🇯🇵 JP
      </button>
    </div>
  );
};

export default LanguageSwitcher;
