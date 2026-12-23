export interface User {
  id: string;
  email: string;
}

export interface Conversation {
  id: string;
  user_id: string;
  title: string | null;
  created_at: string;
  updated_at: string;
}

export interface RetrievedChunk {
  chunk_id: string;
  text: string;
  page_number: number;
  distance: number;
  score?: number;
  document_id?: string;
  document_name?: string;
}

export interface Message {
  id: string;
  conversation_id: string;
  role: 'user' | 'assistant' | 'tool';
  content: string;
  tool_calls?: any;
  tool_results?: {
    retrieved_chunks?: RetrievedChunk[];
    [key: string]: any;
  } | null;
  created_at: string;
  tokens_used?: number;
  retrieved_chunks?: RetrievedChunk[];
}

export interface Document {
  id: string;
  user_id: string;
  conversation_id?: string | null;
  filename: string;
  storage_path: string;
  chroma_collection_id?: string | null;
  status: 'pending' | 'processing' | 'ready' | 'failed';
  error_message?: string | null;
  created_at: string;
  full_text?: string | null;
}

export interface RetrievalResponse {
  question: string;
  document_id: string;
  results: RetrievedChunk[];
}

export interface DocumentSummaryResult {
  document_id: string;
  filename: string;
  summary: string;
  tokens_used: number;
  truncated?: boolean;
  chars_analyzed?: number;
  total_chars?: number;
}

export type StudyMode = 'normal' | '2marks' | '5marks' | '10marks' | 'quiz';

export interface PYQAnalysisResult {
  analysis: string;
  tokens_used: number;
  syllabus_filename: string | null;
  pyq_filenames: string[];
  truncated: boolean;
}

export interface CitationRef {
  pageNumber: number;
  snippet?: string;
  score?: number;
  documentName?: string;
}
