import React, { useState, useEffect } from 'react';
import Login from './components/Login';
import AdminDashboard from './components/AdminDashboard';
import UserDashboard from './components/UserDashboard';
import { LanguageProvider } from './context/LanguageContext';
import { getCurrentUser } from './api/api';
import './App.css';

function App() {
  const [user, setUser] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    checkAuth();
  }, []);

  const checkAuth = async () => {
    const token = localStorage.getItem('token');
    const savedUser = localStorage.getItem('user');

    if (token && savedUser) {
      try {
        // Verify token is still valid
        await getCurrentUser();
        setUser(JSON.parse(savedUser));
      } catch (err) {
        // Token invalid, clear storage
        localStorage.removeItem('token');
        localStorage.removeItem('user');
        setUser(null);
      }
    }

    setLoading(false);
  };

  const handleLoginSuccess = (userData) => {
    setUser(userData);
  };

  const handleLogout = () => {
    setUser(null);
  };

  if (loading) {
    return (
      <div className="app-loading">
        <div className="loading-spinner"></div>
        <div className="loading-text">Loading GRAG System...</div>
      </div>
    );
  }

  if (!user) {
    return (
      <LanguageProvider>
        <Login onLoginSuccess={handleLoginSuccess} />
      </LanguageProvider>
    );
  }

  if (user.role === 'admin') {
    return (
      <LanguageProvider>
        <AdminDashboard user={user} onLogout={handleLogout} />
      </LanguageProvider>
    );
  }

  return (
    <LanguageProvider>
      <UserDashboard user={user} onLogout={handleLogout} />
    </LanguageProvider>
  );
}

export default App;
