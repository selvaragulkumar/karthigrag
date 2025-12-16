# GRAG System - Graph Retrieval Augmented Generation

A stunning full-stack application combining Graph-based RAG with modern authentication, role-based access control, and a beautiful gradient UI.

## 🌟 Features

### 🔐 **Authentication & Authorization**
- Role-based access (Admin + User)
- Session management with JWT-style tokens
- Secure login system

### 👑 **Admin Dashboard**
- **User Management**: Create and delete user accounts
- **Document Processing Pipeline**:
  1. Upload documents (PDF/TXT)
  2. Preprocess (OCR + Translation via Qwen2.5-VL)
  3. Ingest into Neo4j graph database
- Real-time processing status
- Sequential workflow with visual state indicators

### 👤 **User Dashboard**
- **Main GRAG Mode**: Query documents in Neo4j database
- **Isolated RAG Mode**: Upload and query your own documents
- Bilingual Q&A (English ⇄ Japanese)
- Source context with confidence scores
- Beautiful message bubbles and animations

### 🎨 **Premium UI**
- Gorgeous gradient designs (purple to pink)
- Animated floating spheres on login
- Smooth transitions and hover effects
- Real-time typing indicators
- Responsive design for all devices
- Professional glassmorphism effects

## 🏗️ Architecture

```
┌─────────────────────────────────────────────┐
│         React Frontend (Port 3000)           │
│  • Login Page                                │
│  • Admin Dashboard (User Mgmt + Pipeline)    │
│  • User Dashboard (Dual Chat Modes)          │
└────────────────┬────────────────────────────┘
                 │ REST API + JWT Auth
                 ▼
┌─────────────────────────────────────────────┐
│       FastAPI Backend (Port 8000)            │
│  • Authentication & Session Management       │
│  • User CRUD Operations                      │
│  • Document Upload & Processing Control      │
│  • Query Routing (Main / Isolated)           │
└────────────────┬────────────────────────────┘
                 │
         ┌───────┴──────┐
         ▼              ▼
    ┌────────┐     ┌────────┐
    │ Neo4j  │     │ Ollama │
    │   DB   │     │  LLMs  │
    └────────┘     └────────┘
```

## 🚀 Quick Start

### Prerequisites

1. **Python 3.8+** with packages:
   ```bash
   pip install -r requirements.txt
   ```

2. **Node.js 16+** with dependencies:
   ```bash
   cd frontend
   npm install
   ```

3. **Neo4j Database** (running on `bolt://localhost:7687`)
   - Password: `karthi123` (configured in grag_core2.py)

4. **Ollama** with models:
   ```bash
   ollama pull qwen2.5vl:7b    # OCR and translation
   ollama pull mistral:latest   # Answer generation
   ```

### Start the System

Run the startup script:
```bash
start.bat
```

Or manually:

**Terminal 1 - Backend:**
```bash
python api.py
```

**Terminal 2 - Frontend:**
```bash
cd frontend
npm start
```

**Access:**
- Frontend: http://localhost:3000
- Backend API: http://localhost:8000
- API Docs: http://localhost:8000/docs

**Default Admin Login:**
- Username: `admin`
- Password: `admin123`

## 📖 Usage Guide

### As Admin

1. **Login** with admin credentials
2. **Create Users** (User Management tab):
   - Enter username and password
   - Click "Create User"
   - Users can now login with these credentials

3. **Process Documents** (Processing Pipeline tab):
   - **Step 1: Upload**
     - Click file selector
     - Choose PDF or TXT file
     - Click "Upload"

   - **Step 2: Preprocess** (enabled after upload)
     - Click "Start Preprocessing"
     - Wait for OCR + translation to complete
     - Monitor real-time progress

   - **Step 3: Ingest** (enabled after preprocessing)
     - Click "Start Ingestion"
     - Documents loaded into Neo4j
     - Users can now query these documents

### As User

1. **Login** with credentials from admin

2. **Choose Chat Mode:**
   - **Main GRAG** (Neo4j Database)
     - Query all documents processed by admin
     - Persistent graph-based retrieval
     - Full context from database

   - **Isolated RAG** (Your Documents)
     - Upload your own PDF/TXT files
     - Files are private to your account
     - In-memory vector search
     - No database storage

3. **Chat:**
   - Type questions in English or Japanese
   - Receive bilingual responses
   - View source context with page numbers
   - See confidence scores for retrievals

## 📁 Project Structure

```
karthi/
├── api.py                      # FastAPI backend with auth
├── grag_core2.py              # Core GRAG logic
├── requirements.txt            # Python dependencies
├── start.bat                   # Startup script
├── README.md                   # This file
├── .gitignore                  # Git ignore rules
├── input_docs/                 # Admin uploads (main pipeline)
├── processed_json/             # OCR output
├── isolated_docs/              # User uploads (isolated mode)
└── frontend/
    ├── package.json
    ├── public/
    │   └── index.html
    └── src/
        ├── index.js
        ├── index.css
        ├── App.js              # Main app with routing
        ├── App.css             # App styles
        ├── api/
        │   └── api.js          # API client
        └── components/
            ├── Login.js        # Login page
            ├── Login.css
            ├── AdminDashboard.js
            ├── AdminDashboard.css
            ├── UserDashboard.js
            └── UserDashboard.css
```

## 🔧 API Endpoints

### Authentication
- `POST /auth/login` - Login
- `POST /auth/logout` - Logout
- `GET /auth/me` - Get current user

### Admin Only
- `POST /admin/users` - Create user
- `GET /admin/users` - List users
- `DELETE /admin/users/{username}` - Delete user
- `POST /admin/upload` - Upload documents
- `POST /admin/preprocess` - Start preprocessing
- `POST /admin/ingest` - Start ingestion
- `GET /admin/processing-status` - Get pipeline status

### User Endpoints
- `POST /user/upload` - Upload for isolated mode
- `GET /user/documents` - List uploaded documents

### Query
- `POST /query/main` - Query main GRAG (Neo4j)
- `POST /query/isolated` - Query isolated RAG (in-memory)

## ⚙️ Configuration

Edit `grag_core2.py` CONFIG section:

```python
CONFIG = {
    "NEO4J_URI": "bolt://localhost:7687",
    "NEO4J_USER": "neo4j",
    "NEO4J_PASSWORD": "karthi123",
    "OLLAMA_BASE_URL": "http://localhost:11434",
    "EMBED_MODEL": "sentence-transformers/all-MiniLM-L6-v2",
    # ... more settings
}
```

## 🛠️ Troubleshooting

### Backend Won't Start
```bash
# Check Python packages
pip list | findstr "fastapi neo4j"

# Verify Neo4j is running
curl http://localhost:7474

# Check Ollama
curl http://localhost:11434/api/tags
```

### Frontend Won't Start
```bash
# Check Node modules
cd frontend
npm install

# Check port 3000
netstat -ano | findstr :3000
```

### Login Fails
- Verify backend is running on port 8000
- Check browser console (F12) for errors
- Default credentials: `admin` / `admin123`

### Processing Stuck
- Check backend terminal for errors
- Verify Ollama models are downloaded
- Check Neo4j connection
- Processing can take minutes for large PDFs

### No Query Results
- Ensure documents are ingested (admin must complete pipeline)
- Check that Neo4j has data
- Try lowering MIN_SCORE in grag_core2.py

## 🎯 Tips

- **Start Small**: Test with 1-2 page PDFs first
- **Preprocessing Time**: OCR can take 30-60 seconds per page
- **Isolated Mode**: Processes documents on-the-fly (slower than main mode)
- **Bilingual**: Try questions in Japanese! システムは日本語にも対応しています
- **Context Review**: Check retrieved chunks to understand answers

## 🔐 Security Notes

### Current Implementation
- In-memory session storage
- Plain text passwords
- Suitable for development/demo

### Production Recommendations
1. Use PostgreSQL or MongoDB for users/sessions
2. Hash passwords with bcrypt
3. Use real JWT tokens with refresh mechanism
4. Enable HTTPS
5. Add rate limiting
6. Restrict CORS origins
7. Implement audit logging
8. Add password policies

## 📊 Performance

- **Upload**: Instant
- **Preprocessing**: 30-60 sec/page (GPU dependent)
- **Ingestion**: 10-20 sec/document
- **Query (Main)**: 2-5 seconds
- **Query (Isolated)**: 5-15 seconds (processes on-the-fly)

## 🆘 Support

If you encounter issues:

1. Check backend terminal for error messages
2. Check frontend browser console (F12)
3. Verify all prerequisites are running:
   - Neo4j on port 7687
   - Ollama on port 11434
   - Backend on port 8000
   - Frontend on port 3000
4. Review this README thoroughly

## 📝 License

Internal use. Dependencies:
- Neo4j: GPL/Commercial
- Ollama models: Check individual licenses
- sentence-transformers: Apache 2.0

## 🙏 Credits

Built with:
- **Backend**: FastAPI, Neo4j, Ollama, sentence-transformers
- **Frontend**: React, Axios
- **Models**: Qwen2.5-VL (OCR), Mistral (Answers)
- **Design**: Gradient magic & smooth animations 💜

---

**Made with 💣 for an absolutely stunning user experience!**
