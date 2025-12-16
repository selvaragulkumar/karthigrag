@echo off
cls
echo.
echo ╔══════════════════════════════════════════════════════╗
echo ║                                                      ║
echo ║               GRAG SYSTEM - START                    ║
echo ║                                                      ║
echo ║     Graph Retrieval Augmented Generation            ║
echo ║                                                      ║
echo ╚══════════════════════════════════════════════════════╝
echo.

REM Create necessary directories
if not exist input_docs mkdir input_docs
if not exist processed_json mkdir processed_json
if not exist isolated_docs mkdir isolated_docs

echo 📋 Prerequisites Check:
echo.
echo    [1/4] Checking Python dependencies...
python -c "import fastapi, neo4j, sentence_transformers" 2>nul && (
    echo    ✅ All Python packages installed
) || (
    echo    ❌ Missing Python packages
    echo    Run: pip install -r requirements.txt
    echo.
    pause
    exit /b 1
)

echo    [2/4] Checking Node modules...
if exist frontend\node_modules (
    echo    ✅ Node modules installed
) else (
    echo    ❌ Node modules missing
    echo    Run: cd frontend ^&^& npm install
    echo.
    pause
    exit /b 1
)

echo    [3/4] Checking Neo4j...
curl -s http://localhost:7474 >nul 2>&1 && (
    echo    ✅ Neo4j is running
) || (
    echo    ⚠️  Neo4j may not be running on port 7474
    echo    Make sure Neo4j is started before proceeding
)

echo    [4/4] Checking Ollama...
curl -s http://localhost:11434/api/tags >nul 2>&1 && (
    echo    ✅ Ollama is running
) || (
    echo    ⚠️  Ollama may not be running
    echo    Make sure Ollama is started with required models:
    echo       - qwen2.5vl:7b  (OCR and translation)
    echo       - mistral:latest (answer generation)
)

echo.
echo ════════════════════════════════════════════════════════
echo.
echo 🚀 To Start the System:
echo.
echo    Open TWO separate terminal windows:
echo.
echo    Terminal 1 - Backend:
echo       python api.py
echo.
echo    Terminal 2 - Frontend:
echo       cd frontend
echo       npm start
echo.
echo    Then open browser to: http://localhost:3000
echo.
echo ════════════════════════════════════════════════════════
echo.
echo 🔐 Default Login:
echo    Username: admin
echo    Password: admin123
echo.
echo 📖 Features:
echo    • Admin: User management + document processing pipeline
echo    • User: Dual chat modes (Main GRAG + Isolated RAG)
echo    • Bilingual Q^&A (English + Japanese)
echo    • Beautiful gradient UI with animations
echo.
echo 📚 Documentation: README.md
echo 🔧 API Docs: http://localhost:8000/docs
echo.
pause
