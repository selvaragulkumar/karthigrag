import axios from 'axios';

const API_BASE_URL = 'http://localhost:8000';

// Create axios instance
const api = axios.create({
  baseURL: API_BASE_URL,
});

// Add token to requests
api.interceptors.request.use((config) => {
  const token = localStorage.getItem('token');
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

// Handle auth errors
api.interceptors.response.use(
  (response) => response,
  (error) => {
    if (error.response?.status === 401) {
      localStorage.removeItem('token');
      localStorage.removeItem('user');
      window.location.href = '/';
    }
    return Promise.reject(error);
  }
);

// Auth APIs
export const login = (username, password) =>
  api.post('/auth/login', { username, password });

export const logout = () => api.post('/auth/logout');

export const getCurrentUser = () => api.get('/auth/me');

// Admin APIs
export const createUser = (username, password) =>
  api.post('/admin/users', { username, password });

export const listUsers = () => api.get('/admin/users');

export const deleteUser = (username) => api.delete(`/admin/users/${username}`);

export const adminUpload = (file) => {
  const formData = new FormData();
  formData.append('file', file);
  return api.post('/admin/upload', formData);
};

export const adminPreprocess = () => api.post('/admin/preprocess');

export const adminIngest = () => api.post('/admin/ingest');

export const getProcessingStatus = () => api.get('/admin/processing-status');

export const adminClearProcessed = () => api.delete('/admin/clear-processed');

export const adminClearInput = () => api.delete('/admin/clear-input');

export const adminClearGraph = () => api.delete('/admin/clear-graph');

export const adminClearAll = () => api.delete('/admin/clear-all');

// User APIs
export const userUpload = (file) => {
  const formData = new FormData();
  formData.append('file', file);
  return api.post('/user/upload', formData);
};

export const userListDocuments = () => api.get('/user/documents');

// Query APIs
export const queryMain = (question) =>
  api.post('/query/main', { question });

export const queryIsolated = (question) =>
  api.post('/query/isolated', { question });

export default api;
