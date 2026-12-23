import React, { useState } from 'react';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { X, Sparkles, FileText, Loader2, Zap } from 'lucide-react';
import { api } from '../../api/client';
import type { Document, PYQAnalysisResult } from '../../types';
import '../DocumentSummary/DocumentSummaryModal.css';

interface Props {
  token: string;
  documents: Document[];
  onClose: () => void;
}

export const PYQAnalyzerModal: React.FC<Props> = ({ token, documents, onClose }) => {
  const readyDocs = documents.filter((d) => d.status === 'ready');
  const [syllabusId, setSyllabusId] = useState<string>('');
  const [pyqIds, setPyqIds] = useState<string[]>(() =>
    readyDocs.slice(0, Math.min(2, readyDocs.length)).map((d) => d.id)
  );
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PYQAnalysisResult | null>(null);

  const togglePyq = (id: string) => {
    setPyqIds((prev) => {
      if (prev.includes(id)) return prev.filter((x) => x !== id);
      if (prev.length >= 5) return prev;
      return [...prev, id];
    });
  };

  const handleAnalyze = async () => {
    if (pyqIds.length === 0) {
      setError('Select at least 1 Past Year Question Paper PDF.');
      return;
    }
    setLoading(true);
    setError(null);
    try {
      const res = await api.analyzePYQ(token, pyqIds, syllabusId || null);
      setResult(res);
    } catch (err: any) {
      setError(err?.message || 'Failed to analyze PYQ documents.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="doc-summary-overlay" onClick={onClose}>
      <div className="doc-summary-modal" onClick={(e) => e.stopPropagation()}>
        <div className="doc-summary-header">
          <div className="summary-title-group">
            <Sparkles size={18} color="var(--accent-primary)" />
            <span className="summary-filename">PYQ Analyzer (Exam Priority Report)</span>
          </div>
          <button className="summary-close-btn" onClick={onClose} aria-label="Close PYQ Analyzer">
            <X size={18} />
          </button>
        </div>

        <div className="doc-summary-content">
          {!result && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginBottom: '14px' }}>
              <div>
                <label style={{ display: 'block', fontSize: '12px', marginBottom: '4px', color: 'var(--text-muted)' }}>
                  Syllabus PDF (optional)
                </label>
                <select
                  value={syllabusId}
                  onChange={(e) => setSyllabusId(e.target.value)}
                  style={{
                    width: '100%',
                    padding: '8px',
                    borderRadius: '6px',
                    background: 'var(--bg-card)',
                    color: 'var(--text-primary)',
                    border: '1px solid var(--border-color)',
                  }}
                >
                  <option value="">None (analyze PYQs only)</option>
                  {readyDocs.map((d) => (
                    <option key={d.id} value={d.id}>
                      {d.filename}
                    </option>
                  ))}
                </select>
              </div>

              <div>
                <div style={{ fontSize: '12px', marginBottom: '6px', color: 'var(--text-muted)' }}>
                  Select 1–5 PYQ PDFs ({pyqIds.length}/5 selected)
                </div>
                <div style={{ display: 'flex', flexDirection: 'column', gap: '6px' }}>
                  {readyDocs.map((d) => {
                    const checked = pyqIds.includes(d.id);
                    return (
                      <label
                        key={d.id}
                        style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: '8px',
                          padding: '6px 10px',
                          borderRadius: '6px',
                          border: '1px solid var(--border-color)',
                          cursor: 'pointer',
                          fontSize: '13px',
                        }}
                      >
                        <input
                          type="checkbox"
                          checked={checked}
                          onChange={() => togglePyq(d.id)}
                          disabled={!checked && pyqIds.length >= 5}
                        />
                        <FileText size={14} />
                        <span>{d.filename}</span>
                      </label>
                    );
                  })}
                </div>
              </div>

              <button
                type="button"
                onClick={handleAnalyze}
                disabled={loading || pyqIds.length === 0}
                style={{
                  padding: '9px 14px',
                  borderRadius: '6px',
                  border: 'none',
                  background: 'var(--accent-primary)',
                  color: '#fff',
                  fontWeight: 600,
                  cursor: loading || pyqIds.length === 0 ? 'not-allowed' : 'pointer',
                }}
              >
                {loading ? 'Analyzing PYQs...' : 'Generate Exam Priority Report'}
              </button>
            </div>
          )}

          {loading && (
            <div className="summary-loading-state">
              <Loader2 className="summary-spinner" size={28} />
              <p>Cross-referencing topics, repeated questions, and mark weightage...</p>
            </div>
          )}

          {error && (
            <div className="summary-error-state">
              <p>⚠️ {error}</p>
            </div>
          )}

          {!loading && result && (
            <div className="summary-body">
              <div className="summary-badge-bar">
                <span className="summary-badge">
                  <Sparkles size={13} color="var(--accent-primary)" />
                  {result.pyq_filenames.length} PYQ(s)
                  {result.syllabus_filename ? ' + Syllabus' : ''}
                </span>
                {result.tokens_used > 0 && (
                  <span className="summary-badge">
                    <Zap size={13} color="#f59e0b" />
                    {result.tokens_used} tokens
                  </span>
                )}
                {result.truncated && (
                  <span className="summary-badge">Partial analysis (long PDFs)</span>
                )}
                <button
                  type="button"
                  onClick={() => setResult(null)}
                  className="summary-badge"
                  style={{ cursor: 'pointer', marginLeft: 'auto' }}
                >
                  Re-select PDFs
                </button>
              </div>
              <div className="summary-markdown">
                <ReactMarkdown
                  remarkPlugins={[remarkGfm]}
                  urlTransform={(url) =>
                    url.startsWith('http://') || url.startsWith('https://') || url.startsWith('mailto:')
                      ? url
                      : ''
                  }
                >
                  {result.analysis}
                </ReactMarkdown>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
