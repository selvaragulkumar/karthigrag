import React, { useState, useEffect } from 'react';
import axios from 'axios';

const DocumentProcessor = () => {
  const [status, setStatus] = useState(null);
  const [processing, setProcessing] = useState(false);
  const [message, setMessage] = useState('');
  const [error, setError] = useState('');

  const fetchStatus = async () => {
    try {
      const response = await axios.get('/status');
      setStatus(response.data);
    } catch (err) {
      console.error('Failed to fetch status:', err);
    }
  };

  useEffect(() => {
    fetchStatus();
    const interval = setInterval(fetchStatus, 3000); // Poll every 3 seconds
    return () => clearInterval(interval);
  }, []);

  const handlePreprocess = async () => {
    setProcessing(true);
    setError('');
    setMessage('');

    try {
      const response = await axios.post('/preprocess');
      if (response.data.ok) {
        setMessage(`Started preprocessing ${response.data.files.pdfs.length} PDF(s) and ${response.data.files.txts.length} TXT file(s)`);
      } else {
        setError(response.data.message);
      }
    } catch (err) {
      setError(err.response?.data?.detail || 'Preprocessing failed');
    } finally {
      setProcessing(false);
    }
  };

  const handleIngest = async () => {
    setProcessing(true);
    setError('');
    setMessage('');

    try {
      const response = await axios.post('/ingest');
      if (response.data.ok) {
        setMessage(`Started ingestion of ${response.data.files.length} JSON file(s) into Neo4j`);
      } else {
        setError(response.data.message);
      }
    } catch (err) {
      setError(err.response?.data?.detail || 'Ingestion failed');
    } finally {
      setProcessing(false);
    }
  };

  if (!status) {
    return <div className="processor-container">Loading status...</div>;
  }

  const isPreprocessing = status.processing.preprocessing;
  const isIngesting = status.processing.ingesting;
  const hasProcessingError = status.processing.error;

  return (
    <div className="processor-container">
      <h2>Document Processing</h2>

      <div className="status-grid">
        <div className="status-card">
          <h3>Input Documents</h3>
          <div className="status-number">{status.documents.input_docs}</div>
          <p>Ready for preprocessing</p>
        </div>

        <div className="status-card">
          <h3>Processed JSON</h3>
          <div className="status-number">{status.documents.processed_json}</div>
          <p>Ready for ingestion</p>
        </div>

        <div className="status-card">
          <h3>Isolated Documents</h3>
          <div className="status-number">{status.documents.isolated_docs}</div>
          <p>For isolated mode queries</p>
        </div>
      </div>

      <div className="processing-actions">
        <div className="action-group">
          <h3>Step 1: Preprocess</h3>
          <p>Convert PDFs to JSON with OCR and translation</p>
          <button
            onClick={handlePreprocess}
            disabled={processing || isPreprocessing || status.documents.input_docs === 0}
            className="btn btn-primary"
          >
            {isPreprocessing ? 'Preprocessing...' : 'Run Preprocessing'}
          </button>
          {status.processing.last_preprocess && (
            <div className="last-run">
              Last run: {new Date(status.processing.last_preprocess).toLocaleString()}
            </div>
          )}
        </div>

        <div className="action-group">
          <h3>Step 2: Ingest</h3>
          <p>Load processed documents into Neo4j</p>
          <button
            onClick={handleIngest}
            disabled={processing || isIngesting || status.documents.processed_json === 0}
            className="btn btn-secondary"
          >
            {isIngesting ? 'Ingesting...' : 'Run Ingestion'}
          </button>
          {status.processing.last_ingest && (
            <div className="last-run">
              Last run: {new Date(status.processing.last_ingest).toLocaleString()}
            </div>
          )}
        </div>
      </div>

      {message && <div className="message success">{message}</div>}
      {error && <div className="message error">{error}</div>}
      {hasProcessingError && (
        <div className="message error">
          Processing Error: {status.processing.error}
        </div>
      )}
    </div>
  );
};

export default DocumentProcessor;
