import React, { useState } from 'react';
import {
  X,
  FileText,
  Bookmark,
  Layers,
  Sparkles,
  Database,
  Search,
  CheckCircle2,
  Clock,
  AlertCircle
} from 'lucide-react';
import type { Document, RetrievedChunk, CitationRef } from '../../types';
import './SourceInspector.css';

interface SourceInspectorProps {
  isOpen: boolean;
  onClose: () => void;
  activeDocument: Document | null;
  documents: Document[];
  activeCitation: CitationRef | null;
  latestRetrievedChunks?: RetrievedChunk[];
  onSelectDocument: (doc: Document) => void;
  onOpenSummary: (doc: Document) => void;
}

export const SourceInspector: React.FC<SourceInspectorProps> = ({
  isOpen,
  onClose,
  activeDocument,
  documents,
  activeCitation,
  latestRetrievedChunks = [],
  onSelectDocument,
  onOpenSummary,
}) => {
  const [activeTab, setActiveTab] = useState<'sources' | 'documents' | 'retrieval'>('sources');

  if (!isOpen) return null;

  return (
    <aside className="source-inspector-panel">
      {/* Header */}
      <div className="inspector-header">
        <div className="inspector-header-left">
          <Layers size={16} className="inspector-accent-icon" />
          <span className="inspector-title">Knowledge & Source Inspector</span>
        </div>
        <button
          className="inspector-close-btn"
          onClick={onClose}
          aria-label="Close inspector panel"
          title="Close panel"
        >
          <X size={16} />
        </button>
      </div>

      {/* Tabs */}
      <div className="inspector-nav-tabs">
        <button
          className={`inspector-tab-btn ${activeTab === 'sources' ? 'active' : ''}`}
          onClick={() => setActiveTab('sources')}
        >
          <Bookmark size={13} />
          <span>Citations ({latestRetrievedChunks.length})</span>
        </button>

        <button
          className={`inspector-tab-btn ${activeTab === 'documents' ? 'active' : ''}`}
          onClick={() => setActiveTab('documents')}
        >
          <FileText size={13} />
          <span>Documents ({documents.length})</span>
        </button>
      </div>

      {/* Content Body */}
      <div className="inspector-body">
        {/* TAB 1: CITATIONS & RETRIEVED CHUNKS */}
        {activeTab === 'sources' && (
          <div className="inspector-tab-content">
            {activeCitation && (
              <div className="active-citation-highlight-banner">
                <div className="citation-banner-header">
                  <Bookmark size={14} color="var(--citation-text)" />
                  <span className="citation-badge-text">Selected: Page {activeCitation.pageNumber}</span>
                </div>
                {activeCitation.snippet && (
                  <p className="citation-banner-text">"{activeCitation.snippet}"</p>
                )}
              </div>
            )}

            <div className="section-subtitle">
              <span>Retrieved RAG Passages</span>
              <span className="section-pill">{latestRetrievedChunks.length} passages</span>
            </div>

            {latestRetrievedChunks.length === 0 ? (
              <div className="empty-inspector-state">
                <Search size={28} className="empty-state-icon" />
                <p className="empty-state-title">No citations active yet</p>
                <p className="empty-state-desc">
                  Ask a question with an attached PDF to retrieve grounded passages, or click any 
                  <span className="demo-pill">Page X</span> citation badge in the chat.
                </p>
              </div>
            ) : (
              <div className="chunks-list">
                {latestRetrievedChunks.map((chunk, index) => {
                  const chunkDocName = chunk.document_name || activeDocument?.filename;
                  const samePage = activeCitation?.pageNumber === chunk.page_number;
                  const sameDoc =
                    !activeCitation?.documentName ||
                    !chunkDocName ||
                    activeCitation.documentName === chunkDocName;
                  const isMatchingCitation = samePage && sameDoc;
                  const relevanceScore = chunk.score ? Math.round(chunk.score * 100) : null;

                  return (
                    <div
                      key={chunk.chunk_id || index}
                      className={`chunk-card ${isMatchingCitation ? 'highlighted' : ''}`}
                    >
                      <div className="chunk-header">
                        <div className="chunk-page-tag">
                          <Bookmark size={12} />
                          <span>Page {chunk.page_number}</span>
                        </div>

                        {relevanceScore !== null && (
                          <div className="relevance-score-badge" title="Cosine similarity relevance to your question">
                            <span>{relevanceScore}% match</span>
                          </div>
                        )}
                      </div>

                      <div className="chunk-text">
                        {chunk.text}
                      </div>

                      {chunkDocName && (
                        <div className="chunk-footer">
                          <FileText size={11} />
                          <span className="chunk-doc-title">{chunkDocName}</span>
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}

        {/* TAB 2: ATTACHED DOCUMENTS & METADATA */}
        {activeTab === 'documents' && (
          <div className="inspector-tab-content">
            <div className="section-subtitle">
              <span>Conversation Knowledge Base</span>
              <span className="section-pill">{documents.length}</span>
            </div>

            {documents.length === 0 ? (
              <div className="empty-inspector-state">
                <FileText size={28} className="empty-state-icon" />
                <p className="empty-state-title">No documents attached</p>
                <p className="empty-state-desc">
                  Attach or drag a PDF into the composer to index it for semantic RAG retrieval.
                </p>
              </div>
            ) : (
              <div className="documents-inspector-list">
                {documents.map((doc) => {
                  const isActive = activeDocument?.id === doc.id;

                  return (
                    <div
                      key={doc.id}
                      className={`doc-inspector-card ${isActive ? 'active-doc' : ''}`}
                      onClick={() => onSelectDocument(doc)}
                    >
                      <div className="doc-card-top">
                        <div className="doc-card-icon">
                          <FileText size={16} />
                        </div>
                        <div className="doc-card-info">
                          <div className="doc-card-name" title={doc.filename}>
                            {doc.filename}
                          </div>
                          <div className="doc-card-meta">
                            {doc.status === 'ready' && (
                              <span className="status-indicator ready">
                                <CheckCircle2 size={11} /> Indexed & Ready
                              </span>
                            )}
                            {doc.status === 'processing' && (
                              <span className="status-indicator processing">
                                <Clock size={11} /> Embedding chunks...
                              </span>
                            )}
                            {doc.status === 'failed' && (
                              <span className="status-indicator failed">
                                <AlertCircle size={11} /> Processing error
                              </span>
                            )}
                          </div>
                        </div>
                      </div>

                      <div className="doc-card-actions">
                        {doc.status === 'ready' && (
                          <button
                            className="doc-action-btn"
                            onClick={(e) => {
                              e.stopPropagation();
                              onOpenSummary(doc);
                            }}
                            title="Generate structured AI executive summary"
                          >
                            <Sparkles size={12} color="var(--accent-primary)" />
                            <span>Executive Summary</span>
                          </button>
                        )}
                        <span className="doc-badge-pill">
                          {isActive ? 'Active Context' : 'Click to ground'}
                        </span>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </div>

      {/* Footer Info */}
      <div className="inspector-footer">
        <div className="footer-status-row">
          <Database size={13} color="var(--accent-primary)" />
          <span>ChromaDB Vector Store Grounding</span>
        </div>
        <p className="footer-disclaimer">
          Citations are directly retrieved from your PDF chunks and verified against model responses.
        </p>
      </div>
    </aside>
  );
};
