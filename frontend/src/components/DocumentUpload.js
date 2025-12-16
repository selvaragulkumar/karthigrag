import React, { useState } from 'react';
import axios from 'axios';

const DocumentUpload = ({ onUploadSuccess }) => {
  const [selectedFile, setSelectedFile] = useState(null);
  const [mode, setMode] = useState('main');
  const [uploading, setUploading] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const handleFileSelect = (event) => {
    const file = event.target.files[0];
    if (file) {
      if (file.name.endsWith('.pdf') || file.name.endsWith('.txt')) {
        setSelectedFile(file);
        setError('');
        setMessage('');
      } else {
        setError('Please select a PDF or TXT file');
        setSelectedFile(null);
      }
    }
  };

  const handleUpload = async () => {
    if (!selectedFile) {
      setError('Please select a file first');
      return;
    }

    setUploading(true);
    setError('');
    setMessage('');

    const formData = new FormData();
    formData.append('file', selectedFile);
    formData.append('mode', mode);

    try {
      const response = await axios.post('/upload', formData, {
        headers: {
          'Content-Type': 'multipart/form-data',
        },
      });

      setMessage(`File "${response.data.filename}" uploaded successfully to ${response.data.mode} mode!`);
      setSelectedFile(null);
      if (onUploadSuccess) {
        onUploadSuccess(response.data);
      }
    } catch (err) {
      setError(err.response?.data?.detail || 'Upload failed. Please try again.');
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="upload-container">
      <h2>Upload Document</h2>

      <div className="upload-mode">
        <label>
          <input
            type="radio"
            value="main"
            checked={mode === 'main'}
            onChange={(e) => setMode(e.target.value)}
          />
          Main Pipeline (Neo4j)
        </label>
        <label>
          <input
            type="radio"
            value="isolated"
            checked={mode === 'isolated'}
            onChange={(e) => setMode(e.target.value)}
          />
          Isolated Mode (In-Memory)
        </label>
      </div>

      <div className="file-input-wrapper">
        <input
          type="file"
          accept=".pdf,.txt"
          onChange={handleFileSelect}
          disabled={uploading}
          id="file-input"
        />
        <label htmlFor="file-input" className="file-input-label">
          {selectedFile ? selectedFile.name : 'Choose PDF or TXT file'}
        </label>
      </div>

      <button
        onClick={handleUpload}
        disabled={!selectedFile || uploading}
        className="btn btn-primary"
      >
        {uploading ? 'Uploading...' : 'Upload'}
      </button>

      {message && <div className="message success">{message}</div>}
      {error && <div className="message error">{error}</div>}
    </div>
  );
};

export default DocumentUpload;
