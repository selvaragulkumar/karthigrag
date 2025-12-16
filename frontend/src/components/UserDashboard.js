import React, { useState, useRef, useEffect } from 'react';
import {
  queryMain,
  queryIsolated,
  userUpload,
  userListDocuments,
  logout,
} from '../api/api';
import { useTranslation } from '../hooks/useTranslation';
import LanguageSwitcher from './LanguageSwitcher';
import './UserDashboard.css';

const UserDashboard = ({ user, onLogout }) => {
  const [mode, setMode] = useState('main'); // 'main' or 'isolated'
  const { t } = useTranslation();
  
  // Main GRAG chat state
  const [mainMessages, setMainMessages] = useState([]);
  const [mainInput, setMainInput] = useState('');
  const [mainLoading, setMainLoading] = useState(false);
  
  // Isolated RAG chat state
  const [isolatedMessages, setIsolatedMessages] = useState([]);
  const [isolatedInput, setIsolatedInput] = useState('');
  const [isolatedLoading, setIsolatedLoading] = useState(false);
  
  const [uploadedDocs, setUploadedDocs] = useState([]);
  const [uploading, setUploading] = useState(false);
  const mainMessagesEndRef = useRef(null);
  const isolatedMessagesEndRef = useRef(null);

  useEffect(() => {
    if (mode === 'isolated') {
      fetchUserDocuments();
    }
  }, [mode]);

  useEffect(() => {
    if (mode === 'main') {
      mainMessagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [mainMessages]);

  useEffect(() => {
    if (mode === 'isolated') {
      isolatedMessagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  }, [isolatedMessages]);

  const scrollToBottom = () => {
    if (mode === 'main') {
      mainMessagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    } else {
      isolatedMessagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
    }
  };

  const fetchUserDocuments = async () => {
    try {
      const response = await userListDocuments();
      setUploadedDocs(response.data.documents);
    } catch (err) {
      console.error('Failed to fetch documents');
    }
  };

  const handleFileUpload = async (e) => {
    const file = e.target.files[0];
    if (!file) return;

    if (!file.name.endsWith('.pdf') && !file.name.endsWith('.txt')) {
      alert('Only PDF and TXT files are supported');
      return;
    }

    setUploading(true);
    try {
      await userUpload(file);
      fetchUserDocuments();
      addIsolatedSystemMessage(`✅ File "${file.name}" uploaded successfully!`);
    } catch (err) {
      addIsolatedSystemMessage(`❌ Upload failed: ${err.response?.data?.detail || 'Unknown error'}`);
    } finally {
      setUploading(false);
    }
  };

  const addMainSystemMessage = (text) => {
    setMainMessages((prev) => [
      ...prev,
      {
        type: 'system',
        text,
        timestamp: new Date().toISOString(),
      },
    ]);
  };

  const addIsolatedSystemMessage = (text) => {
    setIsolatedMessages((prev) => [
      ...prev,
      {
        type: 'system',
        text,
        timestamp: new Date().toISOString(),
      },
    ]);
  };

  const handleMainSubmit = async (e) => {
    e.preventDefault();

    if (!mainInput.trim() || mainLoading) return;

    const userMessage = {
      type: 'user',
      text: mainInput,
      timestamp: new Date().toISOString(),
    };

    setMainMessages((prev) => [...prev, userMessage]);
    setMainInput('');
    setMainLoading(true);

    try {
      const response = await queryMain(mainInput);

      const botMessage = {
        type: 'bot',
        timestamp: new Date().toISOString(),
        data: response.data,
      };

      setMainMessages((prev) => [...prev, botMessage]);
    } catch (err) {
      const errorMessage = {
        type: 'error',
        text: err.response?.data?.detail || 'Query failed. Please try again.',
        timestamp: new Date().toISOString(),
      };
      setMainMessages((prev) => [...prev, errorMessage]);
    } finally {
      setMainLoading(false);
    }
  };

  const handleIsolatedSubmit = async (e) => {
    e.preventDefault();

    if (!isolatedInput.trim() || isolatedLoading) return;

    const userMessage = {
      type: 'user',
      text: isolatedInput,
      timestamp: new Date().toISOString(),
    };

    setIsolatedMessages((prev) => [...prev, userMessage]);
    setIsolatedInput('');
    setIsolatedLoading(true);

    try {
      const response = await queryIsolated(isolatedInput);

      const botMessage = {
        type: 'bot',
        timestamp: new Date().toISOString(),
        data: response.data,
      };
      setIsolatedMessages((prev) => [...prev, botMessage]);
    } catch (err) {
      const errorMessage = {
        type: 'error',
        text: err.response?.data?.detail || 'Query failed. Please try again.',
        timestamp: new Date().toISOString(),
      };
      setIsolatedMessages((prev) => [...prev, errorMessage]);
    } finally {
      setIsolatedLoading(false);
    }
  };

  const handleLogout = async () => {
    try {
      await logout();
    } catch (err) {
      // Ignore
    }
    localStorage.removeItem('token');
    localStorage.removeItem('user');
    onLogout();
  };

  const renderMessage = (message, index) => {
    if (message.type === 'user') {
      return (
        <div key={index} className="message user-message">
          <div className="message-bubble">
            <div className="message-content">{message.text}</div>
            <div className="message-time">
              {new Date(message.timestamp).toLocaleTimeString()}
            </div>
          </div>
          <div className="message-avatar">👤</div>
        </div>
      );
    }

    if (message.type === 'system') {
      return (
        <div key={index} className="message system-message">
          <div className="message-content">{message.text}</div>
        </div>
      );
    }

    if (message.type === 'error') {
      return (
        <div key={index} className="message error-message">
          <div className="message-content">
            <span className="error-icon">⚠️</span>
            {message.text}
          </div>
        </div>
      );
    }

    if (message.type === 'bot') {
      const { data } = message;

      return (
        <div key={index} className="message bot-message">
          <div className="message-avatar bot">🤖</div>
          <div className="message-bubble">
            {!data.ok ? (
              <div className="no-answer">
                <div className="no-answer-icon">🔍</div>
                <p>{data.message_en || t('user.noAnswerFound')}</p>
                {data.message_ja && <p className="japanese-text">{data.message_ja}</p>}
              </div>
            ) : (
              <div className="answer-content">
                <div className="answer-box">
                  <div className="answer-label">{t('user.englishAnswer')}</div>
                  <p className="answer-text">{data.answer_en}</p>
                </div>

                {data.answer_ja && (
                  <div className="answer-box japanese">
                    <div className="answer-label">{t('user.japaneseAnswer')}</div>
                    <p className="answer-text japanese-text">{data.answer_ja}</p>
                  </div>
                )}

                {data.retrieved && data.retrieved.length > 0 && (
                  <div className="context-section">
                    <div className="context-header">
                      <span className="context-icon">📚</span>
                      <span className="context-title">
                        Context ({data.retrieved.length} chunks)
                      </span>
                    </div>
                    <div className="context-chunks">
                      {data.retrieved.slice(0, 3).map((chunk, i) => (
                        <div key={i} className="chunk">
                          <div className="chunk-header">
                            <span className="chunk-doc">📄 {chunk.document_name}</span>
                            <span className="chunk-meta">
                              Page {chunk.page_no} • Chunk {chunk.chunk_index}
                            </span>
                            <span className="chunk-score">
                              {(chunk.score * 100).toFixed(1)}%
                            </span>
                          </div>
                          <div className="chunk-text">{chunk.translated_text}</div>
                        </div>
                      ))}
                      {data.retrieved.length > 3 && (
                        <div className="more-chunks">
                          + {data.retrieved.length - 3} more chunks
                        </div>
                      )}
                    </div>
                  </div>
                )}
              </div>
            )}
            <div className="message-time">
              {new Date(message.timestamp).toLocaleTimeString()}
            </div>
          </div>
        </div>
      );
    }

    return null;
  };

  if (mode === 'main') {
    return (
      <div className="user-dashboard main-mode">
        <div className="dashboard-sidebar">
          <div className="sidebar-header">
            <div className="sidebar-logo">
              <span className="logo-icon">🤖</span>
              <span className="logo-text">{t('user.title')}</span>
            </div>
            <div className="user-badge">
              <span className="user-icon">👤</span>
              <span className="user-name">{user.username}</span>
            </div>
          </div>

          <div className="mode-selector">
            <div className="mode-title">{t('user.chatMode')}</div>
            <button
              className={`mode-btn ${mode === 'main' ? 'active' : ''}`}
              onClick={() => setMode('main')}
            >
              <span className="mode-icon">🗄️</span>
              <div className="mode-info">
                <div className="mode-name">{t('user.mainGRAG')}</div>
                <div className="mode-desc">{t('user.mainGRAGDesc')}</div>
              </div>
            </button>
            <button
              className={`mode-btn ${mode === 'isolated' ? 'active' : ''}`}
              onClick={() => setMode('isolated')}
            >
              <span className="mode-icon">📁</span>
              <div className="mode-info">
                <div className="mode-name">{t('user.isolatedRAG')}</div>
                <div className="mode-desc">{t('user.isolatedRAGDesc')}</div>
              </div>
            </button>
          </div>

          <button className="logout-btn" onClick={handleLogout}>
            <span>🚪</span>
            <span>{t('common.logout')}</span>
          </button>
        </div>

        <div className="chat-main">
          <div className="chat-header">
            <div className="header-content">
              <div className="chat-title">
                <span className="chat-icon">🗄️</span>
                <span>{t('user.mainGRAGChat')}</span>
              </div>
              <div className="chat-status">
                <span className="status-dot"></span>
                <span>{t('user.online')}</span>
              </div>
            </div>
            <LanguageSwitcher />
          </div>

          <div className="chat-messages">
            {mainMessages.length === 0 ? (
              <div className="welcome-screen">
                <div className="welcome-icon">🤖</div>
                <h2>{t('user.welcomeMain')}</h2>
                <p>{t('user.welcomeMainDesc')}</p>
                <div className="example-questions">
                  <div className="example-title">{t('user.tryAsking')}:</div>
                  <div className="example-item">• {t('user.exampleQ1')}</div>
                  <div className="example-item">• {t('user.exampleQ2')}</div>
                  <div className="example-item">• {t('user.exampleQ3')}</div>
                </div>
              </div>
            ) : (
              <>
                {mainMessages.map((msg, idx) => renderMessage(msg, idx))}
                {mainLoading && (
                  <div className="message bot-message loading">
                    <div className="message-avatar bot">🤖</div>
                    <div className="message-bubble">
                      <div className="typing-indicator">
                        <span></span>
                        <span></span>
                        <span></span>
                      </div>
                    </div>
                  </div>
                )}
                <div ref={mainMessagesEndRef} />
              </>
            )}
          </div>

          <form onSubmit={handleMainSubmit} className="chat-input-area">
            <input
              type="text"
              value={mainInput}
              onChange={(e) => setMainInput(e.target.value)}
              placeholder={t('user.askQuestion')}
              disabled={mainLoading}
              className="chat-input"
            />
            <button type="submit" disabled={mainLoading || !mainInput.trim()} className="send-btn">
              <span>{mainLoading ? '⏳' : '🚀'}</span>
            </button>
          </form>
        </div>
      </div>
    );
  }

  // Isolated RAG Mode - Completely different layout
  return (
    <div className="user-dashboard isolated-mode">
      {/* Header Bar */}
      <div className="isolated-header">
        <div className="isolated-header-left">
          <button 
            className="back-btn"
            onClick={() => setMode('main')}
            title={t('user.backToMainGRAG')}
          >
            <span>← {t('user.mainGRAG')}</span>
          </button>
          <div className="isolated-title">
            <span className="isolated-icon">📁</span>
            <span>{t('user.isolatedRAGChat')}</span>
          </div>
        </div>
        <div className="isolated-header-right">
          <LanguageSwitcher />
          <span className="user-badge-small">
            <span>👤</span>
            <span>{user.username}</span>
          </span>
          <button className="logout-btn-small" onClick={handleLogout}>
            <span>🚪</span>
          </button>
        </div>
      </div>

      {/* Main Content */}
      <div className="isolated-container">
        {/* Left Panel - Upload & Documents */}
        <div className="isolated-left-panel">
          <div className="upload-card">
            <div className="upload-header">
              <span className="upload-icon">📤</span>
              <h3>{t('user.uploadDocuments')}</h3>
            </div>
            <p className="upload-desc">{t('user.uploadDocumentsDesc')}</p>
            
            <input
              type="file"
              id="doc-upload-isolated"
              accept=".pdf,.txt"
              onChange={handleFileUpload}
              disabled={uploading}
              style={{ display: 'none' }}
            />
            <label htmlFor="doc-upload-isolated" className="upload-btn-large">
              <span className="upload-btn-icon">{uploading ? '⏳' : '📁'}</span>
              <span className="upload-btn-text">
                {uploading ? t('common.uploading') : t('user.chooseFile')}
              </span>
            </label>
          </div>

          <div className="documents-card">
            <div className="documents-header">
              <span className="docs-icon">📚</span>
              <h3>{t('user.yourDocuments')} ({uploadedDocs.length})</h3>
            </div>
            <div className="documents-list">
              {uploadedDocs.length === 0 ? (
                <div className="empty-state">
                  <span className="empty-icon">📂</span>
                  <p>{t('user.noDocumentsYet')}</p>
                  <p className="empty-hint">{t('user.uploadToGetStarted')}</p>
                </div>
              ) : (
                uploadedDocs.map((doc, i) => (
                  <div key={i} className="doc-item-large">
                    <span className="doc-icon-large">📄</span>
                    <div className="doc-info">
                      <span className="doc-name">{doc.filename}</span>
                      <span className="doc-size">{doc.size || 'N/A'}</span>
                    </div>
                  </div>
                ))
              )}
            </div>
          </div>
        </div>

        {/* Right Panel - Chat */}
        <div className="isolated-right-panel">
          <div className="chat-header isolated">
            <div className="chat-title">
              <span className="chat-icon">💬</span>
              <span>{t('user.chatWithDocuments')}</span>
            </div>
            <div className="chat-status">
              <span className="status-dot"></span>
              <span>{t('user.ready')}</span>
            </div>
          </div>

          <div className="chat-messages">
            {isolatedMessages.length === 0 ? (
              <div className="welcome-screen">
                <div className="welcome-icon">💬</div>
                <h2>{t('user.welcomeIsolated')}</h2>
                <p>{t('user.welcomeIsolatedDesc')}</p>
                <div className="example-questions">
                  <div className="example-title">{t('user.tryAsking')}:</div>
                  <div className="example-item">• {t('user.exampleQ4')}</div>
                  <div className="example-item">• {t('user.exampleQ5')}</div>
                  <div className="example-item">• {t('user.exampleQ6')}</div>
                </div>
              </div>
            ) : (
              <>
                {isolatedMessages.map((msg, idx) => renderMessage(msg, idx))}
                {isolatedLoading && (
                  <div className="message bot-message loading">
                    <div className="message-avatar bot">🤖</div>
                    <div className="message-bubble">
                      <div className="typing-indicator">
                        <span></span>
                        <span></span>
                        <span></span>
                      </div>
                    </div>
                  </div>
                )}
                <div ref={isolatedMessagesEndRef} />
              </>
            )}
          </div>

          <form onSubmit={handleIsolatedSubmit} className="chat-input-area">
            <input
              type="text"
              value={isolatedInput}
              onChange={(e) => setIsolatedInput(e.target.value)}
              placeholder={t('user.askQuestion')}
              disabled={isolatedLoading}
              className="chat-input"
            />
            <button type="submit" disabled={isolatedLoading || !isolatedInput.trim()} className="send-btn">
              <span>{isolatedLoading ? '⏳' : '🚀'}</span>
            </button>
          </form>
        </div>
      </div>
    </div>
  );
};

export default UserDashboard;
