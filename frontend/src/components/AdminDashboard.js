import React, { useState, useEffect } from 'react';
import {
  createUser,
  listUsers,
  deleteUser,
  adminUpload,
  adminPreprocess,
  adminIngest,
  adminClearProcessed,
  adminClearInput,
  adminClearGraph,
  adminClearAll,
  getProcessingStatus,
  logout,
} from '../api/api';
import { useTranslation } from '../hooks/useTranslation';
import LanguageSwitcher from './LanguageSwitcher';
import './AdminDashboard.css';

const AdminDashboard = ({ user, onLogout }) => {
  const [activeTab, setActiveTab] = useState('pipeline');
  const [users, setUsers] = useState([]);
  const [newUsername, setNewUsername] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [message, setMessage] = useState({ type: '', text: '' });
  const [processingStatus, setProcessingStatus] = useState(null);
  const [selectedFile, setSelectedFile] = useState(null);
  const [uploading, setUploading] = useState(false);
  const { t } = useTranslation();

  useEffect(() => {
    if (activeTab === 'users') {
      fetchUsers();
    } else if (activeTab === 'pipeline' || activeTab === 'data') {
      fetchProcessingStatus();
      const interval = setInterval(fetchProcessingStatus, 3000);
      return () => clearInterval(interval);
    }
  }, [activeTab]);

  const fetchUsers = async () => {
    try {
      const response = await listUsers();
      setUsers(response.data.users);
    } catch (err) {
      showMessage('error', 'Failed to load users');
    }
  };

  const fetchProcessingStatus = async () => {
    try {
      const response = await getProcessingStatus();
      setProcessingStatus(response.data);
    } catch (err) {
      console.error('Failed to fetch status:', err);
    }
  };

  const showMessage = (type, text) => {
    setMessage({ type, text });
    setTimeout(() => setMessage({ type: '', text: '' }), 5000);
  };

  const handleCreateUser = async (e) => {
    e.preventDefault();
    try {
      await createUser(newUsername, newPassword);
      showMessage('success', `User "${newUsername}" created successfully!`);
      setNewUsername('');
      setNewPassword('');
      fetchUsers();
    } catch (err) {
      showMessage('error', err.response?.data?.detail || 'Failed to create user');
    }
  };

  const handleDeleteUser = async (username) => {
    if (!window.confirm(`Delete user "${username}"?`)) return;

    try {
      await deleteUser(username);
      showMessage('success', `User "${username}" deleted`);
      fetchUsers();
    } catch (err) {
      showMessage('error', 'Failed to delete user');
    }
  };

  const handleFileSelect = (e) => {
    const file = e.target.files[0];
    if (file) {
      if (file.name.endsWith('.pdf') || file.name.endsWith('.txt')) {
        setSelectedFile(file);
        showMessage('', '');
      } else {
        showMessage('error', 'Only PDF and TXT files are supported');
        setSelectedFile(null);
      }
    }
  };

  const handleUpload = async () => {
    if (!selectedFile) {
      showMessage('error', 'Please select a file');
      return;
    }

    setUploading(true);
    try {
      await adminUpload(selectedFile);
      showMessage('success', `"${selectedFile.name}" uploaded successfully!`);
      setSelectedFile(null);
      fetchProcessingStatus();
    } catch (err) {
      showMessage('error', 'Upload failed');
    } finally {
      setUploading(false);
    }
  };

  const handlePreprocess = async () => {
    try {
      const response = await adminPreprocess();
      if (response.data.ok) {
        showMessage('success', response.data.message);
      } else {
        showMessage('error', response.data.message);
      }
    } catch (err) {
      showMessage('error', 'Preprocessing failed');
    }
  };

  const handleIngest = async () => {
    try {
      const response = await adminIngest();
      if (response.data.ok) {
        showMessage('success', response.data.message);
      } else {
        showMessage('error', response.data.message);
      }
    } catch (err) {
      showMessage('error', 'Ingestion failed');
    }
  };

  const handleClearProcessed = async () => {
    if (!window.confirm('Delete all processed JSON files? This action cannot be undone.')) return;

    try {
      const response = await adminClearProcessed();
      showMessage('success', `Deleted ${response.data.deleted_count} processed file(s)`);
      fetchProcessingStatus();
    } catch (err) {
      showMessage('error', 'Failed to clear processed files');
    }
  };

  const handleClearInput = async () => {
    if (!window.confirm('Delete all input documents? This action cannot be undone.')) return;

    try {
      const response = await adminClearInput();
      showMessage('success', `Deleted ${response.data.deleted_count} input file(s)`);
      fetchProcessingStatus();
    } catch (err) {
      showMessage('error', 'Failed to clear input files');
    }
  };

  const handleClearGraph = async () => {
    if (!window.confirm('Clear all data from Neo4j graph database? This action cannot be undone.')) return;

    try {
      const response = await adminClearGraph();
      showMessage('success', `Cleared ${response.data.deleted_count} nodes from graph database`);
      fetchProcessingStatus();
    } catch (err) {
      showMessage('error', 'Failed to clear graph database');
    }
  };

  const handleClearAll = async () => {
    if (!window.confirm('Delete ALL data (input, processed, and graph)? This action cannot be undone.')) {
      return;
    }
    if (!window.confirm('⚠️ Are you absolutely sure? This will delete EVERYTHING.')) {
      return;
    }

    try {
      const response = await adminClearAll();
      showMessage('success', 'All data cleared successfully');
      fetchProcessingStatus();
    } catch (err) {
      showMessage('error', 'Failed to clear all data');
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

  return (
    <div className="admin-dashboard">
      <div className="admin-sidebar">
        <div className="sidebar-header">
          <div className="sidebar-logo">
            <span className="logo-icon">🤖</span>
            <span className="logo-text">{t('admin.title')}</span>
          </div>
          <div className="user-badge">
            <span className="user-icon">👑</span>
            <span className="user-name">{user.username}</span>
          </div>
        </div>

        <nav className="sidebar-nav">
          <button
            className={`nav-item ${activeTab === 'pipeline' ? 'active' : ''}`}
            onClick={() => setActiveTab('pipeline')}
          >
            <span className="nav-icon">⚙️</span>
            <span>{t('admin.pipeline')}</span>
          </button>
          <button
            className={`nav-item ${activeTab === 'users' ? 'active' : ''}`}
            onClick={() => setActiveTab('users')}
          >
            <span className="nav-icon">👥</span>
            <span>{t('admin.userManagement')}</span>
          </button>
          <button
            className={`nav-item ${activeTab === 'data' ? 'active' : ''}`}
            onClick={() => setActiveTab('data')}
          >
            <span className="nav-icon">🗑️</span>
            <span>{t('admin.dataManagement')}</span>
          </button>
        </nav>

        <button className="logout-btn" onClick={handleLogout}>
          <span>🚪</span>
          <span>{t('common.logout')}</span>
        </button>
      </div>

      <div className="admin-main">
        <div className="main-header">
          <h1 className="page-title">
            {activeTab === 'pipeline' ? `⚙️ ${t('admin.pipeline')}` : 
             activeTab === 'users' ? `👥 ${t('admin.userManagement')}` :
             `🗑️ ${t('admin.dataManagement')}`}
          </h1>
          <LanguageSwitcher />
        </div>

        {message.text && (
          <div className={`alert alert-${message.type}`}>
            <span className="alert-icon">
              {message.type === 'success' ? '✅' : '⚠️'}
            </span>
            <span>{message.text}</span>
          </div>
        )}

        <div className="main-content">
          {activeTab === 'pipeline' && processingStatus && (
            <div className="pipeline-container">
              {/* Step 1: Upload */}
              <div className="pipeline-card">
                <div className="card-header">
                  <h2>📤 {t('admin.step1')}</h2>
                  <p className="card-subtitle">{t('admin.step1Desc')}</p>
                </div>
                <div className="card-body">
                  <div className="upload-section">
                    <input
                      type="file"
                      id="file-upload"
                      accept=".pdf,.txt"
                      onChange={handleFileSelect}
                      disabled={uploading}
                      style={{ display: 'none' }}
                    />
                    <label htmlFor="file-upload" className="file-select-btn">
                      <span className="btn-icon">📁</span>
                      <span>{selectedFile ? selectedFile.name : t('admin.chooseFile')}</span>
                    </label>
                    <button
                      className="action-btn primary"
                      onClick={handleUpload}
                      disabled={!selectedFile || uploading}
                    >
                      {uploading ? `⏳ ${t('common.uploading')}` : '📤 ' + t('admin.upload')}
                    </button>
                  </div>
                  <div className="status-info">
                    <span className="status-label">{t('admin.filesInQueue')}:</span>
                    <span className="status-value">{processingStatus.documents.input_docs}</span>
                  </div>
                </div>
              </div>

              {/* Step 2: Preprocess */}
              <div className={`pipeline-card ${processingStatus.preprocessing.active ? 'processing' : ''}`}>
                <div className="card-header">
                  <h2>🔄 {t('admin.step2')}</h2>
                  <p className="card-subtitle">{t('admin.step2Desc')}</p>
                </div>
                <div className="card-body">
                  <button
                    className="action-btn primary"
                    onClick={handlePreprocess}
                    disabled={!processingStatus.can_preprocess}
                  >
                    {processingStatus.preprocessing.active ? (
                      <>
                        <span className="spinner-icon">⏳</span>
                        <span>{t('common.processing')}</span>
                      </>
                    ) : (
                      <>
                        <span>🚀</span>
                        <span>{t('admin.startPreprocessing')}</span>
                      </>
                    )}
                  </button>
                  {processingStatus.preprocessing.completed && (
                    <div className="success-badge">
                      <span>✅ {t('common.completed')}</span>
                    </div>
                  )}
                  {processingStatus.preprocessing.error && (
                    <div className="error-badge">
                      <span>❌ {t('common.error')}: {processingStatus.preprocessing.error}</span>
                    </div>
                  )}
                  <div className="status-info">
                    <span className="status-label">{t('admin.processedJsonFiles')}:</span>
                    <span className="status-value">{processingStatus.documents.processed_json}</span>
                  </div>
                </div>
              </div>

              {/* Step 3: Ingest */}
              <div className={`pipeline-card ${!processingStatus.can_ingest ? 'disabled' : ''} ${processingStatus.ingestion.active ? 'processing' : ''}`}>
                <div className="card-header">
                  <h2>💾 {t('admin.step3')}</h2>
                  <p className="card-subtitle">{t('admin.step3Desc')}</p>
                </div>
                <div className="card-body">
                  <button
                    className="action-btn secondary"
                    onClick={handleIngest}
                    disabled={!processingStatus.can_ingest}
                  >
                    {processingStatus.ingestion.active ? (
                      <>
                        <span className="spinner-icon">⏳</span>
                        <span>{t('admin.ingesting')}</span>
                      </>
                    ) : (
                      <>
                        <span>💾</span>
                        <span>{t('admin.startIngestion')}</span>
                      </>
                    )}
                  </button>
                  {!processingStatus.preprocessing.completed && (
                    <div className="info-badge">
                      <span>⚠️ {t('admin.completePreprocessingFirst')}</span>
                    </div>
                  )}
                  {processingStatus.ingestion.completed && (
                    <div className="success-badge">
                      <span>✅ {t('admin.ingestionComplete')}</span>
                    </div>
                  )}
                  {processingStatus.ingestion.error && (
                    <div className="error-badge">
                      <span>❌ {t('common.error')}: {processingStatus.ingestion.error}</span>
                    </div>
                  )}
                </div>
              </div>

              {/* Status Summary */}
              <div className="status-summary">
                <h3>📊 {t('admin.pipelineStatus')}</h3>
                <div className="status-grid">
                  <div className="status-item">
                    <div className="status-icon">📄</div>
                    <div className="status-details">
                      <div className="status-number">{processingStatus.documents.input_docs}</div>
                      <div className="status-text">{t('admin.inputDocs')}</div>
                    </div>
                  </div>
                  <div className="status-item">
                    <div className="status-icon">📋</div>
                    <div className="status-details">
                      <div className="status-number">{processingStatus.documents.processed_json}</div>
                      <div className="status-text">{t('admin.processed')}</div>
                    </div>
                  </div>
                  <div className="status-item">
                    <div className="status-icon">
                      {processingStatus.preprocessing.active ? '⏳' :
                       processingStatus.preprocessing.completed ? '✅' : '⏸️'}
                    </div>
                    <div className="status-details">
                      <div className="status-text">{t('admin.preprocessing')}</div>
                      <div className="status-number">
                        {processingStatus.preprocessing.active ? t('admin.active') :
                         processingStatus.preprocessing.completed ? t('admin.done') : t('admin.pending')}
                      </div>
                    </div>
                  </div>
                  <div className="status-item">
                    <div className="status-icon">
                      {processingStatus.ingestion.active ? '⏳' :
                       processingStatus.ingestion.completed ? '✅' : '⏸️'}
                    </div>
                    <div className="status-details">
                      <div className="status-text">{t('admin.ingestion')}</div>
                      <div className="status-number">
                        {processingStatus.ingestion.active ? t('admin.active') :
                         processingStatus.ingestion.completed ? t('admin.done') : t('admin.pending')}
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}

          {activeTab === 'users' && (
            <div className="users-container">
              <div className="create-user-card">
                <div className="card-header">
                  <h2>➕ {t('admin.createNewUser')}</h2>
                  <p className="card-subtitle">{t('admin.addUsersDesc')}</p>
                </div>
                <form onSubmit={handleCreateUser} className="create-user-form">
                  <div className="form-row">
                    <input
                      type="text"
                      placeholder={t('admin.username')}
                      value={newUsername}
                      onChange={(e) => setNewUsername(e.target.value)}
                      required
                      className="form-input"
                    />
                    <input
                      type="password"
                      placeholder={t('admin.password')}
                      value={newPassword}
                      onChange={(e) => setNewPassword(e.target.value)}
                      required
                      className="form-input"
                    />
                    <button type="submit" className="action-btn primary">
                      <span>➕</span>
                      <span>{t('admin.createUser')}</span>
                    </button>
                  </div>
                </form>
              </div>

              <div className="users-list-card">
                <div className="card-header">
                  <h2>👥 {t('admin.existingUsers')} ({users.length})</h2>
                </div>
                <div className="users-list">
                  {users.length === 0 ? (
                    <div className="empty-state">
                      <span className="empty-icon">👤</span>
                      <p>{t('admin.noUsers')}</p>
                    </div>
                  ) : (
                    users.map((u) => (
                      <div key={u.username} className="user-card">
                        <div className="user-info">
                          <div className="user-avatar">
                            <span>👤</span>
                          </div>
                          <div className="user-details">
                            <div className="user-username">{u.username}</div>
                            <div className="user-meta">
                              <span className="user-role">🏷️ {u.role}</span>
                              <span className="user-date">
                                📅 {new Date(u.created_at).toLocaleDateString()}
                              </span>
                            </div>
                          </div>
                        </div>
                        <button
                          className="delete-btn"
                          onClick={() => handleDeleteUser(u.username)}
                        >
                          <span>🗑️</span>
                        </button>
                      </div>
                    ))
                  )}
                </div>
              </div>
            </div>
          )}

          {activeTab === 'data' && processingStatus && (
            <div className="users-container">
              <div className="create-user-card">
                <div className="card-header">
                  <h2>🗑️ {t('admin.dataManagement')}</h2>
                  <p className="card-subtitle">{t('admin.dataManagementDesc')}</p>
                </div>
                <div className="create-user-form">
                  <div className="status-info" style={{ marginBottom: '2rem', flexDirection: 'column', alignItems: 'flex-start', gap: '1rem' }}>
                    <div style={{ width: '100%' }}>
                      <span className="status-label">📄 {t('admin.inputDocuments')}:</span>
                      <span className="status-value" style={{ marginLeft: '0.5rem' }}>{processingStatus.documents.input_docs} {t('admin.files')}</span>
                    </div>
                    <div style={{ width: '100%' }}>
                      <span className="status-label">📋 {t('admin.processedJsonFiles')}:</span>
                      <span className="status-value" style={{ marginLeft: '0.5rem' }}>{processingStatus.documents.processed_json} {t('admin.files')}</span>
                    </div>
                  </div>

                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '1rem' }}>
                    <button
                      className="action-btn secondary"
                      onClick={handleClearInput}
                      style={{ padding: '1.5rem 1rem' }}
                    >
                      <span>📤</span>
                      <span>{t('admin.deleteInputDocs')}</span>
                    </button>

                    <button
                      className="action-btn secondary"
                      onClick={handleClearProcessed}
                      style={{ padding: '1.5rem 1rem' }}
                    >
                      <span>📋</span>
                      <span>{t('admin.deleteProcessedFiles')}</span>
                    </button>

                    <button
                      className="action-btn secondary"
                      onClick={handleClearGraph}
                      style={{ padding: '1.5rem 1rem' }}
                    >
                      <span>📊</span>
                      <span>{t('admin.clearNeo4j')}</span>
                    </button>

                    <button
                      className="action-btn secondary"
                      onClick={handleClearAll}
                      style={{ padding: '1.5rem 1rem', gridColumn: '1 / -1', background: '#e67e22' }}
                      onMouseEnter={(e) => e.target.style.background = '#d35400'}
                      onMouseLeave={(e) => e.target.style.background = '#e67e22'}
                    >
                      <span>⚠️</span>
                      <span>{t('admin.clearAllData')}</span>
                    </button>
                  </div>
                </div>
              </div>

              <div className="users-list-card">
                <div className="card-header">
                  <h2>📊 Pipeline Status</h2>
                </div>
                <div className="create-user-form" style={{ padding: '2rem' }}>
                  <div style={{ display: 'grid', gridTemplateColumns: 'repeat(2, 1fr)', gap: '1.5rem' }}>
                    <div style={{ padding: '1rem', background: '#f8f9fa', borderRadius: '8px' }}>
                      <div style={{ fontSize: '0.9rem', color: '#666', marginBottom: '0.5rem' }}>Input Documents</div>
                      <div style={{ fontSize: '1.8rem', fontWeight: 'bold', color: '#3498db' }}>{processingStatus.documents.input_docs}</div>
                    </div>
                    <div style={{ padding: '1rem', background: '#f8f9fa', borderRadius: '8px' }}>
                      <div style={{ fontSize: '0.9rem', color: '#666', marginBottom: '0.5rem' }}>Processed JSON</div>
                      <div style={{ fontSize: '1.8rem', fontWeight: 'bold', color: '#3498db' }}>{processingStatus.documents.processed_json}</div>
                    </div>
                    <div style={{ padding: '1rem', background: '#f8f9fa', borderRadius: '8px' }}>
                      <div style={{ fontSize: '0.9rem', color: '#666', marginBottom: '0.5rem' }}>Preprocessing</div>
                      <div style={{ fontSize: '1.2rem', fontWeight: 'bold', color: '#27ae60' }}>
                        {processingStatus.preprocessing.completed ? '✅ Completed' : '⏸️ Pending'}
                      </div>
                    </div>
                    <div style={{ padding: '1rem', background: '#f8f9fa', borderRadius: '8px' }}>
                      <div style={{ fontSize: '0.9rem', color: '#666', marginBottom: '0.5rem' }}>Ingestion</div>
                      <div style={{ fontSize: '1.2rem', fontWeight: 'bold', color: '#27ae60' }}>
                        {processingStatus.ingestion.completed ? '✅ Completed' : '⏸️ Pending'}
                      </div>
                    </div>
                  </div>
                </div>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};

export default AdminDashboard;
