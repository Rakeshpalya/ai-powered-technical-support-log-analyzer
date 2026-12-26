# Architecture

The frontend communicates with a versioned FastAPI REST API. JWT-protected routes enforce user ownership for logs, analyses, documents, monitoring endpoints and incidents.

The backend separates database models, security, log parsing, AI provider integration, RAG retrieval and report generation.
