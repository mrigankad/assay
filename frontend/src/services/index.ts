import api from './api';
import type { Claim, Document, Message, SessionInfo, UploadResponse, AuthTokens, LoginRequest, HealthStatus } from '@/types';

// =====================
// Chat Service
// =====================
export const chatService = {
    async sessions(limit = 50): Promise<SessionInfo[]> {
        return (await api.get<{ sessions: SessionInfo[] }>('/chat/sessions', { params: { limit } })).data.sessions;
    },

    /** An earlier conversation, in the shape the screen uses. */
    async getMessages(sessionId: string): Promise<Message[]> {
        const { data } = await api.get(`/chat/history/${encodeURIComponent(sessionId)}`);
        // eslint-disable-next-line @typescript-eslint/no-explicit-any
        return data.messages.map((m: any): Message => ({
            id: m.id, backend_id: m.id, role: m.role, content: m.content, timestamp: new Date(m.timestamp), status: 'done', checked: true,
            kind: m.metadata?.kind ?? 'answer', evidence: m.metadata?.evidence ?? [], citations: m.metadata?.citations, claims: m.metadata?.claims,
            warnings: m.metadata?.warnings, trace_id: m.metadata?.trace_id, latency_ms: m.metadata?.latency_ms, confidence: m.metadata?.confidence,
        }));
    },

    async revise(sessionId: string, messageId: string, text: string, claims: Claim[]): Promise<void> {
        await api.put(`/chat/history/${encodeURIComponent(sessionId)}/${messageId}`, { text, claims });
    },

    async clear(sessionId: string): Promise<void> {
        await api.delete(`/chat/history/${encodeURIComponent(sessionId)}`);
    },
};

// =====================
// Document Service
// =====================
export const documentService = {
    // Upload document
    async upload(file: File): Promise<UploadResponse> {
        const formData = new FormData();
        formData.append('file', file);

        const response = await api.post<UploadResponse>('/ingest', formData, {
            headers: {
                'Content-Type': 'multipart/form-data',
            },
        });
        return response.data;
    },

    // List documents
    async list(): Promise<Document[]> {
        const response = await api.get<{ documents: Document[] }>('/documents');
        return response.data.documents || [];
    },

    // Get document status
    async getStatus(documentId: string): Promise<Document> {
        const response = await api.get<Document>(`/documents/${documentId}`);
        return response.data;
    },

    // Delete document
    async delete(documentId: string) {
        const response = await api.delete(`/documents/${documentId}`);
        return response.data;
    },
};

// =====================
// Auth Service
// =====================
export const authService = {
    // Login
    async login(credentials: LoginRequest): Promise<AuthTokens> {
        const response = await api.post<AuthTokens>('/auth/login', credentials);
        return response.data;
    },

    // Register
    async register(data: { username: string; email: string; password: string }): Promise<AuthTokens> {
        const response = await api.post<AuthTokens>('/auth/register', data);
        return response.data;
    },

    // Refresh token
    async refresh(refreshToken: string): Promise<AuthTokens> {
        const response = await api.post<AuthTokens>('/auth/refresh', { refresh_token: refreshToken });
        return response.data;
    },
};

// =====================
// Health Service
// =====================
export const healthService = {
    // Get health status
    async check(): Promise<HealthStatus> {
        const response = await api.get<HealthStatus>('/health');
        return response.data;
    },

    // Get API info
    async info() {
        const response = await api.get('/');
        return response.data;
    },
};
