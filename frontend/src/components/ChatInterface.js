import React, { useState, useRef, useEffect } from 'react';
import axios from 'axios';

const ChatInterface = () => {
  const [messages, setMessages] = useState([]);
  const [inputText, setInputText] = useState('');
  const [mode, setMode] = useState('main');
  const [loading, setLoading] = useState(false);
  const messagesEndRef = useRef(null);

  const scrollToBottom = () => {
    messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  };

  useEffect(() => {
    scrollToBottom();
  }, [messages]);

  const handleSubmit = async (e) => {
    e.preventDefault();

    if (!inputText.trim() || loading) {
      return;
    }

    const userMessage = {
      type: 'user',
      text: inputText,
      timestamp: new Date().toISOString(),
    };

    setMessages((prev) => [...prev, userMessage]);
    setInputText('');
    setLoading(true);

    try {
      const response = await axios.post('/query', {
        question: inputText,
        mode: mode,
      });

      const botMessage = {
        type: 'bot',
        timestamp: new Date().toISOString(),
        data: response.data,
      };

      setMessages((prev) => [...prev, botMessage]);
    } catch (err) {
      const errorMessage = {
        type: 'error',
        text: err.response?.data?.detail || 'Query failed. Please try again.',
        timestamp: new Date().toISOString(),
      };
      setMessages((prev) => [...prev, errorMessage]);
    } finally {
      setLoading(false);
    }
  };

  const renderMessage = (message, index) => {
    if (message.type === 'user') {
      return (
        <div key={index} className="message user-message">
          <div className="message-content">
            <strong>You:</strong> {message.text}
          </div>
          <div className="message-time">
            {new Date(message.timestamp).toLocaleTimeString()}
          </div>
        </div>
      );
    }

    if (message.type === 'error') {
      return (
        <div key={index} className="message error-message">
          <div className="message-content">
            <strong>Error:</strong> {message.text}
          </div>
        </div>
      );
    }

    if (message.type === 'bot') {
      const { data } = message;

      return (
        <div key={index} className="message bot-message">
          <div className="message-content">
            <strong>GRAG Assistant:</strong>

            {!data.ok ? (
              <div className="no-answer">
                <p>{data.message_en || 'No answer found in the documents.'}</p>
                {data.message_ja && <p className="japanese">{data.message_ja}</p>}
              </div>
            ) : (
              <div className="answer-section">
                <div className="answer-box">
                  <h4>English Answer:</h4>
                  <p>{data.answer_en}</p>
                </div>

                {data.answer_ja && (
                  <div className="answer-box japanese">
                    <h4>Japanese Answer:</h4>
                    <p>{data.answer_ja}</p>
                  </div>
                )}

                {data.retrieved && data.retrieved.length > 0 && (
                  <div className="retrieved-chunks">
                    <h4>Retrieved Context ({data.retrieved.length} chunks):</h4>
                    {data.retrieved.map((chunk, i) => (
                      <div key={i} className="chunk-card">
                        <div className="chunk-header">
                          <span className="chunk-doc">{chunk.document_name}</span>
                          <span className="chunk-meta">
                            Page {chunk.page_no} | Chunk {chunk.chunk_index}
                          </span>
                          <span className="chunk-score">
                            Score: {(chunk.score * 100).toFixed(1)}%
                          </span>
                        </div>
                        <div className="chunk-text">{chunk.translated_text}</div>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </div>
          <div className="message-time">
            {new Date(message.timestamp).toLocaleTimeString()}
          </div>
        </div>
      );
    }

    return null;
  };

  return (
    <div className="chat-container">
      <div className="chat-header">
        <h2>GRAG Chat Interface</h2>
        <div className="mode-selector">
          <label>
            <input
              type="radio"
              value="main"
              checked={mode === 'main'}
              onChange={(e) => setMode(e.target.value)}
            />
            Main (Neo4j)
          </label>
          <label>
            <input
              type="radio"
              value="isolated"
              checked={mode === 'isolated'}
              onChange={(e) => setMode(e.target.value)}
            />
            Isolated (In-Memory)
          </label>
        </div>
      </div>

      <div className="chat-messages">
        {messages.length === 0 ? (
          <div className="empty-state">
            <h3>Welcome to GRAG!</h3>
            <p>Ask questions about your documents in English or Japanese.</p>
            <p>Upload and process documents first, then start chatting.</p>
          </div>
        ) : (
          messages.map((msg, idx) => renderMessage(msg, idx))
        )}
        {loading && (
          <div className="message bot-message loading">
            <div className="message-content">
              <strong>GRAG Assistant:</strong> Thinking...
            </div>
          </div>
        )}
        <div ref={messagesEndRef} />
      </div>

      <form onSubmit={handleSubmit} className="chat-input-form">
        <input
          type="text"
          value={inputText}
          onChange={(e) => setInputText(e.target.value)}
          placeholder="Ask a question in English or Japanese..."
          disabled={loading}
          className="chat-input"
        />
        <button
          type="submit"
          disabled={loading || !inputText.trim()}
          className="btn btn-primary"
        >
          {loading ? 'Sending...' : 'Send'}
        </button>
      </form>
    </div>
  );
};

export default ChatInterface;
