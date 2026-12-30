import csv
import io
import ipaddress
import socket
import time
import threading
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import httpx
from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from reportlab.lib.pagesizes import letter
from reportlab.pdfgen import canvas
from sqlalchemy import func
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.database import Base, engine, get_db
from app.core.security import create_access_token, get_current_user, hash_password, verify_password
from app.models import (
    APIEndpoint, APIHealthCheck, AnalysisResult, Incident, InvestigationHistory,
    KnowledgeDocument, LogEntry, LogFile, User,
)
from app.services.ai_service import generate_structured_analysis, redact_sensitive_data
from app.services.log_parser import classify_entries, parse_log_text
from app.services.rag_service import add_document, delete_document, extract_text, search


Base.metadata.create_all(bind=engine)
app = FastAPI(title="AI-Powered Technical Support & Log Analyzer", version="1.0.0")
def configured_cors_origins() -> list[str]:
    origins = [origin.strip() for origin in settings.frontend_url.split(",") if origin.strip()]
    if settings.environment.lower() not in ("production", "prod"):
        origins.extend(["http://localhost:5173", "http://127.0.0.1:5173"])
    return list(dict.fromkeys(origins))


app.add_middleware(
    CORSMiddleware,
    allow_origins=configured_cors_origins(),
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = Path(settings.data_dir)
UPLOAD_DIR = DATA_DIR / "uploads"
KNOWLEDGE_DIR = DATA_DIR / "knowledge"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
_rate_lock = threading.Lock()
_rate_events: dict[str, list[datetime]] = {}


def rate_limit(key: str, limit: int = 30, window_seconds: int = 60) -> None:
    now = datetime.now()
    with _rate_lock:
        events = [timestamp for timestamp in _rate_events.get(key, []) if (now - timestamp).total_seconds() < window_seconds]
        if len(events) >= limit:
            raise HTTPException(429, "Too many requests; please retry later")
        events.append(now)
        _rate_events[key] = events


class AuthRequest(BaseModel):
    name: str | None = None
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=8, max_length=128)


class IncidentRequest(BaseModel):
    title: str = Field(min_length=2, max_length=255)
    description: str = Field(min_length=2)
    severity: str = "Medium"
    status: str = "Open"
    error_category: str | None = None
    root_cause: dict | None = None
    notes: str | None = None


class EndpointRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    url: str = Field(max_length=2048)
    method: str = "GET"
    payload: dict | None = None
    timeout_seconds: int = Field(default=10, ge=1, le=30)


class AssistantRequest(BaseModel):
    question: str = Field(min_length=2, max_length=4000)
    log_file_id: int | None = None


@app.get("/api/v1/health")
def health():
    return {"status": "ok", "environment": settings.environment}


@app.post("/api/v1/auth/register")
def register(request: AuthRequest, db: Session = Depends(get_db)):
    rate_limit(f"register:{request.email.lower()}", limit=10)
    if db.query(User).filter(User.email == request.email.lower()).first():
        raise HTTPException(409, "Email is already registered")
    user = User(name=request.name or request.email.split("@")[0],
                email=request.email.lower(), password_hash=hash_password(request.password))
    db.add(user)
    db.commit()
    db.refresh(user)
    return {"access_token": create_access_token(user.id), "token_type": "bearer",
            "user": {"id": user.id, "name": user.name, "email": user.email}}


@app.post("/api/v1/auth/login")
def login(request: AuthRequest, db: Session = Depends(get_db)):
    rate_limit(f"login:{request.email.lower()}", limit=20)
    user = db.query(User).filter(User.email == request.email.lower()).first()
    if not user or not verify_password(request.password, user.password_hash):
        raise HTTPException(401, "Invalid email or password")
    return {"access_token": create_access_token(user.id), "token_type": "bearer",
            "user": {"id": user.id, "name": user.name, "email": user.email}}


@app.get("/api/v1/auth/me")
def me(user: User = Depends(get_current_user)):
    return {"id": user.id, "name": user.name, "email": user.email}


@app.post("/api/v1/logs/upload")
async def upload_log(file: UploadFile = File(...), db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".log", ".txt", ".json", ".csv"):
        raise HTTPException(400, "Supported types are .log, .txt, .json and .csv")
    content = await file.read(settings.upload_max_mb * 1024 * 1024 + 1)
    if len(content) > settings.upload_max_mb * 1024 * 1024:
        raise HTTPException(413, "File exceeds upload size limit")
    safe_name = Path(file.filename).name
    timestamp = datetime.now().strftime("%Y%m%d%H%M%S%f")
    stored_path = UPLOAD_DIR / f"{user.id}_{timestamp}_{safe_name}"
    stored_path.write_bytes(content)
    text = content.decode("utf-8", errors="replace")
    records = parse_log_text(text, safe_name)
    log_file = LogFile(user_id=user.id, filename=safe_name, source_path=str(stored_path),
                       file_size=len(content), status="processed")
    db.add(log_file)
    db.flush()
    seen = set()
    entries = []
    for record in records:
        key = (record["timestamp"], record["level"], record["message"])
        if key in seen:
            continue
        seen.add(key)
        entry = LogEntry(log_file_id=log_file.id, **record)
        db.add(entry)
        entries.append(record)
    db.commit()
    db.refresh(log_file)
    return redact_sensitive_data({
        "id": log_file.id, "filename": log_file.filename, "entries": len(entries),
        "statistics": classify_entries(entries), "created_at": log_file.created_at.isoformat(),
    })


@app.get("/api/v1/logs")
def list_logs(db: Session = Depends(get_db), user: User = Depends(get_current_user),
              page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    query = db.query(LogFile).filter(LogFile.user_id == user.id).order_by(LogFile.created_at.desc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return {"items": [{"id": row.id, "filename": row.filename, "file_size": row.file_size,
                       "status": row.status, "created_at": row.created_at.isoformat(),
                       "entry_count": len(row.entries)} for row in rows],
            "total": total, "page": page, "page_size": page_size}


@app.get("/api/v1/logs/{log_id}")
def get_log(log_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(LogFile).filter(LogFile.id == log_id, LogFile.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Log file not found")
    return redact_sensitive_data({
        "id": row.id, "filename": row.filename, "created_at": row.created_at.isoformat(),
        "entries": [{"id": entry.id, "timestamp": entry.timestamp, "level": entry.level,
                     "service": entry.service, "message": entry.message,
                     "line_number": entry.line_number, "original": entry.original}
                    for entry in row.entries],
    })


@app.delete("/api/v1/logs/{log_id}")
def delete_log(log_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(LogFile).filter(LogFile.id == log_id, LogFile.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Log file not found")
    try:
        Path(row.source_path).unlink(missing_ok=True)
    except OSError:
        pass
    db.delete(row)
    db.commit()
    return {"deleted": True}


class AnalysisRequest(BaseModel):
    log_file_id: int = Field(ge=1)


@app.post("/api/v1/analysis/run")
async def run_analysis(request: AnalysisRequest, db: Session = Depends(get_db),
                       user: User = Depends(get_current_user)):
    log_file = db.query(LogFile).filter(LogFile.id == request.log_file_id,
                                        LogFile.user_id == user.id).first()
    if not log_file:
        raise HTTPException(404, "Log file not found")
    entries = [{"timestamp": e.timestamp, "level": e.level, "service": e.service,
                "message": e.message, "line_number": e.line_number, "original": e.original}
               for e in log_file.entries]
    statistics = classify_entries(entries)
    evidence = "\n".join(e["original"] for e in entries if e["level"] in ("WARNING", "ERROR", "CRITICAL"))[:12000]
    context = search(evidence[:500], 5, user.id)
    context_text = "\n".join(f"[{item['title']}] {item['text']}" for item in context)
    prompt = f"Analyse these log records:\n{evidence}\n\nRetrieved technical documentation:\n{context_text or 'No matching documentation found.'}"
    ai = await generate_structured_analysis(prompt)
    analysis = AnalysisResult(user_id=user.id, log_file_id=log_file.id,
                              summary=ai["problem_summary"], statistics=statistics,
                              detected_errors=statistics["most_frequent_errors"], ai_analysis=ai)
    db.add(analysis)
    db.commit()
    db.refresh(analysis)
    return redact_sensitive_data({
        "id": analysis.id, "log_file_id": log_file.id, "summary": analysis.summary,
        "statistics": statistics, "detected_errors": analysis.detected_errors,
        "ai_analysis": ai, "retrieved_context": context,
        "created_at": analysis.created_at.isoformat(),
    })


@app.get("/api/v1/analysis")
def list_analyses(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                  page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    query = db.query(AnalysisResult).filter(AnalysisResult.user_id == user.id).order_by(AnalysisResult.created_at.desc())
    total = query.count()
    rows = query.offset((page - 1) * page_size).limit(page_size).all()
    return redact_sensitive_data({
        "items": [{"id": r.id, "log_file_id": r.log_file_id, "summary": r.summary,
                   "statistics": r.statistics, "created_at": r.created_at.isoformat()} for r in rows],
        "total": total, "page": page, "page_size": page_size,
    })


@app.get("/api/v1/analysis/{analysis_id}")
def get_analysis(analysis_id: int, db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(AnalysisResult).filter(AnalysisResult.id == analysis_id,
                                          AnalysisResult.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Analysis not found")
    return redact_sensitive_data({
        "id": row.id, "log_file_id": row.log_file_id, "summary": row.summary,
        "statistics": row.statistics, "detected_errors": row.detected_errors,
        "ai_analysis": row.ai_analysis, "created_at": row.created_at.isoformat(),
    })


@app.post("/api/v1/knowledge/upload")
async def upload_knowledge(file: UploadFile = File(...), title: str = Form(""),
                           db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in (".pdf", ".txt", ".md"):
        raise HTTPException(400, "Supported types are .pdf, .txt and .md")
    content = await file.read(settings.upload_max_mb * 1024 * 1024 + 1)
    if len(content) > settings.upload_max_mb * 1024 * 1024:
        raise HTTPException(413, "File exceeds upload size limit")
    safe_name = Path(file.filename).name
    stored_path = KNOWLEDGE_DIR / f"{user.id}_{datetime.now().strftime('%Y%m%d%H%M%S%f')}_{safe_name}"
    stored_path.write_bytes(content)
    text = extract_text(stored_path)
    document = KnowledgeDocument(user_id=user.id, title=title or safe_name,
                                 filename=safe_name, source_path=str(stored_path))
    db.add(document)
    db.flush()
    document.chunk_count = add_document(document.id, document.title, text, user.id)
    db.commit()
    db.refresh(document)
    return {"id": document.id, "title": document.title, "filename": document.filename,
            "chunk_count": document.chunk_count, "created_at": document.created_at.isoformat()}


@app.get("/api/v1/knowledge")
def list_knowledge(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(KnowledgeDocument).filter(KnowledgeDocument.user_id == user.id).order_by(KnowledgeDocument.created_at.desc()).all()
    return {"items": [{"id": r.id, "title": r.title, "filename": r.filename,
                       "chunk_count": r.chunk_count, "created_at": r.created_at.isoformat()} for r in rows]}


@app.delete("/api/v1/knowledge/{document_id}")
def remove_knowledge(document_id: int, db: Session = Depends(get_db),
                     user: User = Depends(get_current_user)):
    row = db.query(KnowledgeDocument).filter(KnowledgeDocument.id == document_id,
                                             KnowledgeDocument.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Document not found")
    delete_document(document_id, user.id)
    try:
        Path(row.source_path).unlink(missing_ok=True)
    except OSError:
        pass
    db.delete(row)
    db.commit()
    return {"deleted": True}


class KnowledgeSearch(BaseModel):
    query: str = Field(min_length=2, max_length=4000)
    limit: int = Field(default=5, ge=1, le=20)


@app.post("/api/v1/knowledge/search")
def knowledge_search(request: KnowledgeSearch, user: User = Depends(get_current_user)):
    return {"items": search(request.query, request.limit, user.id)}


@app.post("/api/v1/assistant/chat")
async def assistant_chat(request: AssistantRequest, db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    rate_limit(f"assistant:{user.id}", limit=30)
    evidence = ""
    if request.log_file_id:
        log_file = db.query(LogFile).filter(LogFile.id == request.log_file_id,
                                            LogFile.user_id == user.id).first()
        if log_file:
            evidence = "\n".join(entry.original for entry in log_file.entries[-100:])
    retrieved = search(request.question, 5, user.id)
    context = "\n".join(f"[{item['title']}] {item['text']}" for item in retrieved)
    tool_results = []
    matching_entries = db.query(LogEntry).join(LogFile).filter(
        LogFile.user_id == user.id,
        LogEntry.message.ilike(f"%{request.question[:120]}%"),
    ).limit(20).all()
    if matching_entries:
        tool_results.append({"tool": "search_logs", "count": len(matching_entries),
                             "references": [entry.original for entry in matching_entries[:10]]})
    latest_analyses = db.query(AnalysisResult).filter(AnalysisResult.user_id == user.id).order_by(AnalysisResult.created_at.desc()).limit(5).all()
    if latest_analyses:
        tool_results.append({"tool": "get_error_summary",
                             "summaries": [{"id": row.id, "summary": row.summary, "statistics": row.statistics}
                                           for row in latest_analyses]})
    incidents = db.query(Incident).filter(Incident.user_id == user.id).order_by(Incident.updated_at.desc()).limit(10).all()
    if incidents:
        tool_results.append({"tool": "get_incident_history",
                             "incidents": [{"id": row.id, "title": row.title, "status": row.status,
                                            "severity": row.severity} for row in incidents]})
    endpoint_ids = [row.id for row in db.query(APIEndpoint).filter(APIEndpoint.user_id == user.id).all()]
    if endpoint_ids:
        recent_checks = db.query(APIHealthCheck).filter(APIHealthCheck.endpoint_id.in_(endpoint_ids)).order_by(APIHealthCheck.checked_at.desc()).limit(10).all()
        tool_results.append({"tool": "check_api_health",
                             "checks": [{"status_code": row.status_code, "success": row.success,
                                         "response_time_ms": row.response_time_ms,
                                         "checked_at": row.checked_at.isoformat()} for row in recent_checks]})
    tool_results.append({"tool": "search_documentation", "references": retrieved})
    prompt = f"User question: {request.question}\n\nRelevant logs:\n{evidence[:12000] or 'No logs selected.'}\n\nTechnical documentation:\n{context or 'No matching documentation found.'}\n\nControlled diagnostic tool results:\n{tool_results}"
    answer = await generate_structured_analysis(prompt)
    record = InvestigationHistory(user_id=user.id, question=request.question, answer=answer)
    db.add(record)
    db.commit()
    return redact_sensitive_data({
        "answer": answer,
        "references": retrieved,
        "safe_validation": answer.get("validation_steps", []),
    })


@app.post("/api/v1/assistant/investigate")
async def assistant_investigate(request: AnalysisRequest, db: Session = Depends(get_db),
                                user: User = Depends(get_current_user)):
    return await run_analysis(request, db, user)


def validate_destination(url: str):
    parsed = urlparse(url)
    if parsed.scheme not in ("http", "https"):
        raise HTTPException(400, "Only HTTP and HTTPS endpoints are allowed")
    if not parsed.hostname:
        raise HTTPException(400, "A valid hostname is required")
    try:
        addresses = {item[4][0] for item in socket.getaddrinfo(parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80))}
    except socket.gaierror:
        raise HTTPException(400, "Endpoint hostname could not be resolved")
    for address in addresses:
        ip = ipaddress.ip_address(address)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
            raise HTTPException(400, "Private and local destinations are not allowed")


@app.post("/api/v1/monitor/endpoints")
def create_endpoint(request: EndpointRequest, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    validate_destination(request.url)
    if request.method.upper() not in ("GET", "POST"):
        raise HTTPException(400, "Only GET and POST methods are allowed")
    endpoint = APIEndpoint(user_id=user.id, name=request.name, url=request.url,
                           method=request.method.upper(), payload=request.payload,
                           timeout_seconds=request.timeout_seconds)
    db.add(endpoint)
    db.commit()
    db.refresh(endpoint)
    return {"id": endpoint.id, "name": endpoint.name, "url": endpoint.url,
            "method": endpoint.method, "enabled": endpoint.enabled,
            "created_at": endpoint.created_at.isoformat()}


@app.get("/api/v1/monitor/endpoints")
def list_endpoints(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    rows = db.query(APIEndpoint).filter(APIEndpoint.user_id == user.id).order_by(APIEndpoint.created_at.desc()).all()
    items = []
    for row in rows:
        latest = db.query(APIHealthCheck).filter(APIHealthCheck.endpoint_id == row.id).order_by(APIHealthCheck.checked_at.desc()).first()
        items.append({"id": row.id, "name": row.name, "url": row.url, "method": row.method,
                      "enabled": row.enabled, "latest": None if not latest else {
                          "status_code": latest.status_code, "response_time_ms": latest.response_time_ms,
                          "success": latest.success, "checked_at": latest.checked_at.isoformat()}})
    return {"items": items}


@app.post("/api/v1/monitor/check/{endpoint_id}")
async def check_endpoint(endpoint_id: int, db: Session = Depends(get_db),
                         user: User = Depends(get_current_user)):
    endpoint = db.query(APIEndpoint).filter(APIEndpoint.id == endpoint_id,
                                            APIEndpoint.user_id == user.id).first()
    if not endpoint:
        raise HTTPException(404, "Endpoint not found")
    validate_destination(endpoint.url)
    started = time.perf_counter()
    success = False
    status_code = None
    detail = None
    try:
        async with httpx.AsyncClient(timeout=endpoint.timeout_seconds, follow_redirects=False) as client:
            if endpoint.method == "POST":
                response = await client.post(endpoint.url, json=endpoint.payload or {})
            else:
                response = await client.get(endpoint.url)
            status_code = response.status_code
            success = 200 <= status_code < 400
            detail = f"HTTP {status_code}"
            if not success:
                detail = f"HTTP {status_code}: {response.text[:500]}"
    except httpx.TimeoutException:
        detail = "Request timed out"
    except httpx.RequestError as exc:
        detail = f"Request failed: {exc.__class__.__name__}"
    elapsed = round((time.perf_counter() - started) * 1000, 2)
    check = APIHealthCheck(endpoint_id=endpoint.id, status_code=status_code,
                           response_time_ms=elapsed, success=success, detail=detail)
    db.add(check)
    db.commit()
    db.refresh(check)
    return {"id": check.id, "status_code": status_code, "response_time_ms": elapsed,
            "success": success, "detail": detail, "checked_at": check.checked_at.isoformat()}


@app.get("/api/v1/monitor/history")
def monitor_history(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                    endpoint_id: int | None = None):
    query = db.query(APIHealthCheck).join(APIEndpoint).filter(APIEndpoint.user_id == user.id)
    if endpoint_id:
        query = query.filter(APIHealthCheck.endpoint_id == endpoint_id)
    rows = query.order_by(APIHealthCheck.checked_at.desc()).limit(100).all()
    return {"items": [{"id": r.id, "endpoint_id": r.endpoint_id, "status_code": r.status_code,
                       "response_time_ms": r.response_time_ms, "success": r.success,
                       "detail": r.detail, "checked_at": r.checked_at.isoformat()} for r in rows]}


@app.post("/api/v1/incidents")
def create_incident(request: IncidentRequest, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    if request.severity not in ("Low", "Medium", "High", "Critical"):
        raise HTTPException(400, "Invalid severity")
    if request.status not in ("Open", "Investigating", "Resolved", "Closed"):
        raise HTTPException(400, "Invalid status")
    incident = Incident(user_id=user.id, **request.model_dump())
    db.add(incident)
    db.commit()
    db.refresh(incident)
    return incident_payload(incident)


@app.get("/api/v1/incidents")
def list_incidents(db: Session = Depends(get_db), user: User = Depends(get_current_user),
                   status: str | None = None, severity: str | None = None,
                   search: str | None = None):
    query = db.query(Incident).filter(Incident.user_id == user.id)
    if status:
        query = query.filter(Incident.status == status)
    if severity:
        query = query.filter(Incident.severity == severity)
    if search:
        pattern = f"%{search}%"
        query = query.filter((Incident.title.ilike(pattern)) | (Incident.description.ilike(pattern)))
    rows = query.order_by(Incident.updated_at.desc()).all()
    return {"items": [incident_payload(row) for row in rows]}


@app.get("/api/v1/incidents/{incident_id}")
def get_incident(incident_id: int, db: Session = Depends(get_db),
                 user: User = Depends(get_current_user)):
    row = db.query(Incident).filter(Incident.id == incident_id, Incident.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Incident not found")
    return incident_payload(row)


@app.put("/api/v1/incidents/{incident_id}")
def update_incident(incident_id: int, request: IncidentRequest,
                    db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    row = db.query(Incident).filter(Incident.id == incident_id, Incident.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Incident not found")
    for key, value in request.model_dump(exclude_unset=True).items():
        setattr(row, key, value)
    db.commit()
    db.refresh(row)
    return incident_payload(row)


@app.delete("/api/v1/incidents/{incident_id}")
def delete_incident(incident_id: int, db: Session = Depends(get_db),
                    user: User = Depends(get_current_user)):
    row = db.query(Incident).filter(Incident.id == incident_id, Incident.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Incident not found")
    db.delete(row)
    db.commit()
    return {"deleted": True}


def incident_payload(row: Incident):
    return {"id": row.id, "title": row.title, "description": row.description,
            "severity": row.severity, "status": row.status,
            "error_category": row.error_category, "root_cause": row.root_cause,
            "notes": row.notes, "created_at": row.created_at.isoformat(),
            "updated_at": row.updated_at.isoformat()}


@app.get("/api/v1/dashboard")
def dashboard(db: Session = Depends(get_db), user: User = Depends(get_current_user)):
    log_files = db.query(func.count(LogFile.id)).filter(LogFile.user_id == user.id).scalar() or 0
    entry_counts = dict(
        db.query(LogEntry.level, func.count(LogEntry.id))
        .join(LogFile, LogEntry.log_file_id == LogFile.id)
        .filter(LogFile.user_id == user.id)
        .group_by(LogEntry.level)
        .all()
    )
    total_log_entries = sum(entry_counts.values())
    analyses = db.query(AnalysisResult).filter(AnalysisResult.user_id == user.id).all()
    error_count = entry_counts.get("ERROR", 0)
    warning_count = entry_counts.get("WARNING", 0)
    critical_count = entry_counts.get("CRITICAL", 0)
    incidents = db.query(Incident).filter(Incident.user_id == user.id).all()
    endpoint_ids = [row.id for row in db.query(APIEndpoint).filter(APIEndpoint.user_id == user.id).all()]
    checks = db.query(APIHealthCheck).filter(APIHealthCheck.endpoint_id.in_(endpoint_ids)).order_by(APIHealthCheck.checked_at.desc()).all() if endpoint_ids else []
    latest_by_endpoint = {}
    for check in checks:
        latest_by_endpoint.setdefault(check.endpoint_id, check)
    availability = round(sum(1 for check in latest_by_endpoint.values() if check.success) / len(latest_by_endpoint) * 100, 1) if latest_by_endpoint else 0
    severity = {name: sum(1 for row in incidents if row.severity == name) for name in ("Low", "Medium", "High", "Critical")}
    distribution = {}
    trends = {}
    for row in analyses:
        for level, count in (row.statistics or {}).get("error_distribution", {}).items():
            if level in ("WARNING", "ERROR", "CRITICAL"):
                distribution[level] = distribution.get(level, 0) + count
        for item in (row.statistics or {}).get("error_trends", []):
            bucket = item["bucket"]
            trends[bucket] = trends.get(bucket, 0) + item["count"]
    recent = [{"id": row.id, "summary": row.summary, "created_at": row.created_at.isoformat()}
              for row in sorted(analyses, key=lambda item: item.created_at, reverse=True)[:5]]
    return redact_sensitive_data({
        "total_log_files": log_files, "total_log_entries": total_log_entries,
        "total_errors": error_count, "total_warnings": warning_count,
        "critical_incidents": sum(1 for row in incidents if row.severity == "Critical"),
        "resolved_incidents": sum(1 for row in incidents if row.status in ("Resolved", "Closed")),
        "api_availability": availability, "critical_log_entries": critical_count,
        "recent_investigations": recent, "error_distribution": distribution,
        "incident_severity": severity,
        "error_trends": [{"bucket": bucket, "count": count} for bucket, count in sorted(trends.items())],
    })


def analysis_report_data(analysis: AnalysisResult):
    ai = analysis.ai_analysis or {}
    return redact_sensitive_data({
        "id": analysis.id, "summary": analysis.summary, "statistics": analysis.statistics,
        "detected_errors": analysis.detected_errors, "problem_summary": ai.get("problem_summary"),
        "category": ai.get("category"), "observed_evidence": ai.get("observed_evidence", []),
        "potential_root_causes": ai.get("potential_root_causes", []),
        "confidence": ai.get("confidence"), "recommendations": ai.get("recommendations", []),
        "validation_steps": ai.get("validation_steps", []),
        "relevant_log_references": ai.get("relevant_log_references", []),
        "created_at": analysis.created_at.isoformat(),
    })


def require_analysis(analysis_id: int, db: Session, user: User) -> AnalysisResult:
    row = db.query(AnalysisResult).filter(AnalysisResult.id == analysis_id,
                                          AnalysisResult.user_id == user.id).first()
    if not row:
        raise HTTPException(404, "Analysis not found")
    return row


@app.get("/api/v1/reports/{analysis_id}/json")
def report_json(analysis_id: int, db: Session = Depends(get_db),
                user: User = Depends(get_current_user)):
    return analysis_report_data(require_analysis(analysis_id, db, user))


@app.get("/api/v1/reports/{analysis_id}/csv")
def report_csv(analysis_id: int, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    data = analysis_report_data(require_analysis(analysis_id, db, user))
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(["Field", "Value"])
    for key in ("id", "summary", "category", "confidence", "created_at"):
        writer.writerow([key, data.get(key)])
    writer.writerow(["Detected errors", "Count"])
    for item in data["detected_errors"]:
        writer.writerow([item["message"], item["count"]])
    writer.writerow(["Recommendations"])
    for item in data["recommendations"]:
        writer.writerow([item])
    return StreamingResponse(io.BytesIO(output.getvalue().encode("utf-8")),
                             media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=analysis-{analysis_id}.csv"})


@app.get("/api/v1/reports/{analysis_id}/pdf")
def report_pdf(analysis_id: int, db: Session = Depends(get_db),
               user: User = Depends(get_current_user)):
    data = analysis_report_data(require_analysis(analysis_id, db, user))
    output = io.BytesIO()
    pdf = canvas.Canvas(output, pagesize=letter)
    width, height = letter
    y = height - 60
    pdf.setFont("Helvetica-Bold", 16)
    pdf.drawString(50, y, "Technical Support Analysis Report")
    y -= 35
    pdf.setFont("Helvetica", 10)
    lines = [
        f"Analysis ID: {data['id']}",
        f"Category: {data['category'] or 'Unknown'}",
        f"Confidence: {data['confidence'] or 'Low'}",
        f"Summary: {data['summary']}",
        "",
        "Observed evidence:",
    ]
    lines += [f"- {item}" for item in data["observed_evidence"]]
    lines += ["", "Potential root causes:"]
    lines += [f"- {item}" for item in data["potential_root_causes"]]
    lines += ["", "Recommendations:"]
    lines += [f"- {item}" for item in data["recommendations"]]
    lines += ["", "Validation steps:"]
    lines += [f"- {item}" for item in data["validation_steps"]]
    for line in lines:
        if y < 50:
            pdf.showPage()
            y = height - 50
            pdf.setFont("Helvetica", 10)
        pdf.drawString(50, y, line[:105])
        y -= 16
    pdf.save()
    output.seek(0)
    return StreamingResponse(output, media_type="application/pdf",
                             headers={"Content-Disposition": f"attachment; filename=analysis-{analysis_id}.pdf"})
