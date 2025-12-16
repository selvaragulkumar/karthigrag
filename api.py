#!/usr/bin/env python3
"""
GRAG API with Authentication and User Management
Supports admin and regular user roles with complete document processing pipeline
"""

import os
import glob
import shutil
import secrets
from typing import Dict, Any, Optional, List
from datetime import datetime, timedelta

from fastapi import FastAPI, UploadFile, File, HTTPException, BackgroundTasks, Depends, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pydantic import BaseModel
import uvicorn

# Import the core GRAG functionality
from grag_core2 import (
    CONFIG,
    Embedder,
    Neo4jCore,
    preprocess_docs_to_json,
    ingest_json_files,
    answer_main_bilingual,
    answer_isolated_bilingual,
)

app = FastAPI(title="GRAG API", version="1.0.0")
security = HTTPBearer()

# Enable CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ==================== In-Memory Data Stores ====================
users_db = {
    "admin": {
        "username": "admin",
        "password": "admin123",
        "role": "admin",
        "created_at": datetime.now().isoformat(),
    }
}

sessions = {}

processing_state = {
    "preprocessing": {
        "active": False,
        "completed": False,
        "last_run": None,
        "error": None,
        "files_processed": 0,
    },
    "ingestion": {
        "active": False,
        "completed": False,
        "last_run": None,
        "error": None,
        "chunks_created": 0,
    },
}

# ==================== Pydantic Models ====================
class LoginRequest(BaseModel):
    username: str
    password: str

class CreateUserRequest(BaseModel):
    username: str
    password: str

class QueryRequest(BaseModel):
    question: str

# ==================== Authentication ====================
def create_session_token() -> str:
    return secrets.token_urlsafe(32)

def get_current_user(credentials: HTTPAuthorizationCredentials = Depends(security)) -> Dict[str, Any]:
    token = credentials.credentials
    if token not in sessions:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired session"
        )

    session = sessions[token]
    if datetime.fromisoformat(session["expires_at"]) < datetime.now():
        del sessions[token]
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired"
        )

    return session

def require_admin(user: Dict[str, Any] = Depends(get_current_user)) -> Dict[str, Any]:
    if user["role"] != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin access required"
        )
    return user

# ==================== Authentication Endpoints ====================
@app.post("/auth/login")
async def login(request: LoginRequest):
    """Login endpoint for both admin and regular users"""
    username = request.username
    password = request.password

    if username not in users_db:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )

    user = users_db[username]
    if user["password"] != password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password"
        )

    token = create_session_token()
    sessions[token] = {
        "username": user["username"],
        "role": user["role"],
        "expires_at": (datetime.now() + timedelta(hours=24)).isoformat(),
    }

    return {
        "token": token,
        "user": {
            "username": user["username"],
            "role": user["role"],
        }
    }

@app.post("/auth/logout")
async def logout(user: Dict[str, Any] = Depends(get_current_user), credentials: HTTPAuthorizationCredentials = Depends(security)):
    """Logout current user"""
    token = credentials.credentials
    if token in sessions:
        del sessions[token]
    return {"message": "Logged out successfully"}

@app.get("/auth/me")
async def get_current_user_info(user: Dict[str, Any] = Depends(get_current_user)):
    """Get current user information"""
    return {
        "username": user["username"],
        "role": user["role"],
    }

# ==================== Admin User Management ====================
@app.post("/admin/users")
async def create_user(request: CreateUserRequest, admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Create a new user"""
    if request.username in users_db:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username already exists"
        )

    users_db[request.username] = {
        "username": request.username,
        "password": request.password,
        "role": "user",
        "created_at": datetime.now().isoformat(),
        "created_by": admin["username"],
    }

    return {
        "message": "User created successfully",
        "user": {
            "username": request.username,
            "role": "user",
        }
    }

@app.get("/admin/users")
async def list_users(admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: List all users"""
    users = []
    for username, user_data in users_db.items():
        if username != "admin":
            users.append({
                "username": user_data["username"],
                "role": user_data["role"],
                "created_at": user_data.get("created_at"),
                "created_by": user_data.get("created_by"),
            })
    return {"users": users}

@app.delete("/admin/users/{username}")
async def delete_user(username: str, admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Delete a user"""
    if username == "admin":
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot delete admin user"
        )

    if username not in users_db:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found"
        )

    del users_db[username]

    # Invalidate all sessions for this user
    tokens_to_remove = [token for token, session in sessions.items() if session["username"] == username]
    for token in tokens_to_remove:
        del sessions[token]

    return {"message": f"User {username} deleted successfully"}

# ==================== Admin Document Upload ====================
@app.post("/admin/upload")
async def admin_upload_document(file: UploadFile = File(...), admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Upload documents to main pipeline"""
    try:
        target_dir = CONFIG["INPUT_DOCS_DIR"]
        os.makedirs(target_dir, exist_ok=True)

        if not (file.filename.endswith(".pdf") or file.filename.endswith(".txt")):
            raise HTTPException(
                status_code=400,
                detail="Only PDF and TXT files are supported",
            )

        file_path = os.path.join(target_dir, file.filename)
        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        # Reset processing state when new files are uploaded
        processing_state["preprocessing"]["completed"] = False
        processing_state["ingestion"]["completed"] = False

        return {
            "ok": True,
            "filename": file.filename,
            "path": file_path,
            "message": "File uploaded successfully. Ready for preprocessing.",
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==================== Admin Preprocessing ====================
def run_preprocessing_task():
    """Background task for preprocessing"""
    global processing_state
    try:
        print("\n" + "="*60)
        print("[PREPROCESSING] Starting document preprocessing")
        print("="*60)

        processing_state["preprocessing"]["active"] = True
        processing_state["preprocessing"]["error"] = None

        print(f"[PREPROCESSING] Input directory: {CONFIG['INPUT_DOCS_DIR']}")
        print(f"[PREPROCESSING] Output directory: {CONFIG['PROCESSED_JSON_DIR']}")
        print(f"[PREPROCESSING] DPI setting: {CONFIG['PDF_RENDER_DPI']}")

        preprocess_docs_to_json(
            input_dir=CONFIG["INPUT_DOCS_DIR"],
            output_dir=CONFIG["PROCESSED_JSON_DIR"],
            dpi=CONFIG["PDF_RENDER_DPI"],
        )

        json_files = glob.glob(os.path.join(CONFIG["PROCESSED_JSON_DIR"], "*.json"))

        processing_state["preprocessing"]["completed"] = True
        processing_state["preprocessing"]["last_run"] = datetime.now().isoformat()
        processing_state["preprocessing"]["files_processed"] = len(json_files)

        print(f"[PREPROCESSING] ✅ Complete! Processed {len(json_files)} document(s)")
        print("="*60 + "\n")

    except Exception as e:
        print(f"[PREPROCESSING] ❌ Error: {str(e)}")
        processing_state["preprocessing"]["error"] = str(e)
    finally:
        processing_state["preprocessing"]["active"] = False

@app.post("/admin/preprocess")
async def admin_preprocess(background_tasks: BackgroundTasks, admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Start preprocessing pipeline"""
    if processing_state["preprocessing"]["active"]:
        return {
            "ok": False,
            "message": "Preprocessing is already in progress",
        }

    input_dir = CONFIG["INPUT_DOCS_DIR"]
    if not os.path.exists(input_dir):
        raise HTTPException(status_code=404, detail=f"Input directory not found: {input_dir}")

    pdf_files = glob.glob(os.path.join(input_dir, "*.pdf"))
    txt_files = glob.glob(os.path.join(input_dir, "*.txt"))

    if not pdf_files and not txt_files:
        return {
            "ok": False,
            "message": "No PDF or TXT files found in input_docs/",
        }

    processing_state["ingestion"]["completed"] = False

    background_tasks.add_task(run_preprocessing_task)

    return {
        "ok": True,
        "message": f"Started preprocessing {len(pdf_files)} PDF(s) and {len(txt_files)} TXT file(s)",
        "files": {
            "pdfs": [os.path.basename(f) for f in pdf_files],
            "txts": [os.path.basename(f) for f in txt_files]
        },
    }

# ==================== Admin Ingestion ====================
def run_ingestion_task():
    """Background task for ingestion"""
    global processing_state
    try:
        print("\n" + "="*60)
        print("[INGESTION] Starting Neo4j ingestion")
        print("="*60)

        processing_state["ingestion"]["active"] = True
        processing_state["ingestion"]["error"] = None

        json_dir = CONFIG["JSON_DIR"]
        json_paths = sorted(glob.glob(os.path.join(json_dir, CONFIG["JSON_GLOB"])))

        if not json_paths:
            error_msg = f"No JSON files found in {json_dir}"
            print(f"[INGESTION] ❌ {error_msg}")
            processing_state["ingestion"]["error"] = error_msg
            return

        print(f"[INGESTION] Found {len(json_paths)} JSON file(s) to ingest")
        print(f"[INGESTION] Connecting to Neo4j: {CONFIG['NEO4J_URI']}")

        neo = Neo4jCore(
            uri=CONFIG["NEO4J_URI"],
            user=CONFIG["NEO4J_USER"],
            password=CONFIG["NEO4J_PASSWORD"],
            database=CONFIG.get("NEO4J_DATABASE"),
        )

        print(f"[INGESTION] Loading embedder: {CONFIG['EMBED_MODEL']}")
        embedder = Embedder(CONFIG["EMBED_MODEL"])

        try:
            print("[INGESTION] Creating schema and vector indexes...")
            ingest_json_files(neo, embedder, json_paths)

            processing_state["ingestion"]["completed"] = True
            processing_state["ingestion"]["last_run"] = datetime.now().isoformat()

            print(f"[INGESTION] ✅ Complete! Ingested {len(json_paths)} document(s)")
            print("="*60 + "\n")
        finally:
            neo.close()

    except Exception as e:
        print(f"[INGESTION] ❌ Error: {str(e)}")
        processing_state["ingestion"]["error"] = str(e)
    finally:
        processing_state["ingestion"]["active"] = False

@app.post("/admin/ingest")
async def admin_ingest(background_tasks: BackgroundTasks, admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Start ingestion into Neo4j"""
    if processing_state["ingestion"]["active"]:
        return {
            "ok": False,
            "message": "Ingestion is already in progress",
        }

    if not processing_state["preprocessing"]["completed"]:
        return {
            "ok": False,
            "message": "Please complete preprocessing before ingestion",
        }

    json_dir = CONFIG["JSON_DIR"]
    json_files = glob.glob(os.path.join(json_dir, CONFIG["JSON_GLOB"]))

    if not json_files:
        return {
            "ok": False,
            "message": "No JSON files found. Run preprocessing first.",
        }

    background_tasks.add_task(run_ingestion_task)

    return {
        "ok": True,
        "message": f"Started ingestion of {len(json_files)} JSON file(s)",
        "files": [os.path.basename(f) for f in json_files],
    }

# ==================== Processing Status ====================
@app.get("/admin/processing-status")
async def get_processing_status(admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Get detailed processing status"""
    input_docs = len(glob.glob(os.path.join(CONFIG["INPUT_DOCS_DIR"], "*.pdf"))) + len(
        glob.glob(os.path.join(CONFIG["INPUT_DOCS_DIR"], "*.txt"))
    )
    processed_json = len(glob.glob(os.path.join(CONFIG["PROCESSED_JSON_DIR"], "*.json")))

    return {
        "preprocessing": processing_state["preprocessing"],
        "ingestion": processing_state["ingestion"],
        "documents": {
            "input_docs": input_docs,
            "processed_json": processed_json,
        },
        "can_preprocess": input_docs > 0 and not processing_state["preprocessing"]["active"],
        "can_ingest": (
            processing_state["preprocessing"]["completed"]
            and not processing_state["ingestion"]["active"]
            and processed_json > 0
        ),
    }

# ==================== Admin Delete Operations ====================
@app.delete("/admin/clear-processed")
async def admin_clear_processed(admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Delete all processed JSON files"""
    try:
        json_dir = CONFIG["PROCESSED_JSON_DIR"]
        json_files = glob.glob(os.path.join(json_dir, "*.json"))

        deleted_count = 0
        for file_path in json_files:
            os.remove(file_path)
            deleted_count += 1
            print(f"[DELETE] Removed processed file: {os.path.basename(file_path)}")

        # Reset processing state
        processing_state["preprocessing"]["completed"] = False
        processing_state["ingestion"]["completed"] = False

        return {
            "ok": True,
            "message": f"Deleted {deleted_count} processed JSON file(s)",
            "deleted_count": deleted_count
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/admin/clear-input")
async def admin_clear_input(admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Delete all input documents"""
    try:
        input_dir = CONFIG["INPUT_DOCS_DIR"]
        pdf_files = glob.glob(os.path.join(input_dir, "*.pdf"))
        txt_files = glob.glob(os.path.join(input_dir, "*.txt"))
        all_files = pdf_files + txt_files

        deleted_count = 0
        for file_path in all_files:
            os.remove(file_path)
            deleted_count += 1
            print(f"[DELETE] Removed input file: {os.path.basename(file_path)}")

        # Reset processing state
        processing_state["preprocessing"]["completed"] = False
        processing_state["ingestion"]["completed"] = False

        return {
            "ok": True,
            "message": f"Deleted {deleted_count} input document(s)",
            "deleted_count": deleted_count
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/admin/clear-graph")
async def admin_clear_graph(admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Clear all data from Neo4j graph database"""
    try:
        neo = Neo4jCore(
            uri=CONFIG["NEO4J_URI"],
            user=CONFIG["NEO4J_USER"],
            password=CONFIG["NEO4J_PASSWORD"],
            database=CONFIG.get("NEO4J_DATABASE"),
        )

        try:
            with neo._session() as session:
                # Delete all nodes and relationships
                result = session.run("MATCH (n) DETACH DELETE n RETURN count(n) as deleted")
                deleted_count = result.single()["deleted"]
                print(f"[DELETE] Cleared {deleted_count} nodes from Neo4j graph")

            # Reset ingestion state
            processing_state["ingestion"]["completed"] = False

            return {
                "ok": True,
                "message": f"Cleared {deleted_count} nodes from graph database",
                "deleted_count": deleted_count
            }

        finally:
            neo.close()

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/admin/clear-all")
async def admin_clear_all(admin: Dict[str, Any] = Depends(require_admin)):
    """Admin: Clear everything - input, processed, and graph"""
    try:
        # Clear input
        input_result = await admin_clear_input(admin)
        # Clear processed
        processed_result = await admin_clear_processed(admin)
        # Clear graph
        graph_result = await admin_clear_graph(admin)

        return {
            "ok": True,
            "message": "Cleared all data successfully",
            "input_deleted": input_result["deleted_count"],
            "processed_deleted": processed_result["deleted_count"],
            "graph_deleted": graph_result["deleted_count"],
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==================== User Document Upload (Isolated Mode) ====================
@app.post("/user/upload")
async def user_upload_document(file: UploadFile = File(...), user: Dict[str, Any] = Depends(get_current_user)):
    """User: Upload document for isolated RAG mode"""
    try:
        target_dir = CONFIG["ISOLATED_DOCS_DIR"]
        os.makedirs(target_dir, exist_ok=True)

        if not (file.filename.endswith(".pdf") or file.filename.endswith(".txt")):
            raise HTTPException(
                status_code=400,
                detail="Only PDF and TXT files are supported",
            )

        safe_filename = f"{user['username']}_{file.filename}"
        file_path = os.path.join(target_dir, safe_filename)

        with open(file_path, "wb") as buffer:
            shutil.copyfileobj(file.file, buffer)

        return {
            "ok": True,
            "filename": file.filename,
            "stored_as": safe_filename,
            "message": "File uploaded successfully for isolated RAG",
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.get("/user/documents")
async def user_list_documents(user: Dict[str, Any] = Depends(get_current_user)):
    """User: List their uploaded documents"""
    try:
        isolated_dir = CONFIG["ISOLATED_DOCS_DIR"]
        if not os.path.exists(isolated_dir):
            return {"documents": []}

        prefix = f"{user['username']}_"
        all_files = glob.glob(os.path.join(isolated_dir, f"{prefix}*"))

        documents = []
        for file_path in all_files:
            filename = os.path.basename(file_path)
            original_name = filename[len(prefix):]
            documents.append({
                "filename": original_name,
                "stored_as": filename,
                "size": os.path.getsize(file_path),
                "uploaded_at": datetime.fromtimestamp(os.path.getctime(file_path)).isoformat(),
            })

        return {"documents": documents}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.delete("/user/documents/{filename}")
async def user_delete_document(filename: str, user: Dict[str, Any] = Depends(get_current_user)):
    """User: Delete their uploaded document"""
    try:
        isolated_dir = CONFIG["ISOLATED_DOCS_DIR"]
        safe_filename = f"{user['username']}_{filename}"
        file_path = os.path.join(isolated_dir, safe_filename)

        if not os.path.exists(file_path):
            raise HTTPException(status_code=404, detail="Document not found")

        os.remove(file_path)
        print(f"[DELETE] User {user['username']} deleted {filename}")

        return {
            "ok": True,
            "message": f"Document '{filename}' deleted successfully"
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==================== Query Endpoints ====================
@app.post("/query/main")
async def query_main(request: QueryRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """Query main GRAG system (Neo4j)"""
    try:
        result = answer_main_bilingual(request.question)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

@app.post("/query/isolated")
async def query_isolated(request: QueryRequest, user: Dict[str, Any] = Depends(get_current_user)):
    """Query isolated RAG system (in-memory)"""
    try:
        result = answer_isolated_bilingual(request.question)
        return result
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

# ==================== System Status ====================
@app.get("/status")
async def get_system_status():
    """Public: Get basic system status"""
    return {
        "service": "GRAG API",
        "status": "running",
        "version": "1.0.0",
    }

@app.get("/")
async def root():
    """API root"""
    return {
        "service": "GRAG API",
        "version": "1.0.0",
        "status": "running",
        "docs": "/docs",
        "endpoints": {
            "auth": "/auth/login, /auth/logout, /auth/me",
            "admin": "/admin/users, /admin/upload, /admin/preprocess, /admin/ingest",
            "user": "/user/upload, /user/documents",
            "query": "/query/main, /query/isolated",
        },
    }

# ==================== Main ====================
if __name__ == "__main__":
    # Ensure required directories exist
    os.makedirs(CONFIG["INPUT_DOCS_DIR"], exist_ok=True)
    os.makedirs(CONFIG["PROCESSED_JSON_DIR"], exist_ok=True)
    os.makedirs(CONFIG["ISOLATED_DOCS_DIR"], exist_ok=True)

    print("=" * 60)
    print("GRAG API - Advanced Authentication System")
    print("=" * 60)
    print(f"Input docs: {CONFIG['INPUT_DOCS_DIR']}")
    print(f"Processed JSON: {CONFIG['PROCESSED_JSON_DIR']}")
    print(f"Isolated docs: {CONFIG['ISOLATED_DOCS_DIR']}")
    print(f"Neo4j: {CONFIG['NEO4J_URI']}")
    print(f"Ollama: {CONFIG['OLLAMA_BASE_URL']}")
    print("=" * 60)
    print("Default Admin Credentials:")
    print("  Username: admin")
    print("  Password: admin123")
    print("=" * 60)
    print("API Documentation: http://localhost:8000/docs")
    print("=" * 60)

    uvicorn.run(app, host="0.0.0.0", port=8000)
